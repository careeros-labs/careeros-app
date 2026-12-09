"""Accept an offer into a contract, undo it within 30 minutes, read, extend and end contracts, and
list the contract-end reminders.

The application moves through the tracker's own change_stage in the same transaction, so its
version and history stay right; the undo is a new move back, never a deleted event.
"""

import calendar
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo as tracker
from careeros_api.identity import Principal
from careeros_api.offers import rates
from careeros_api.offers import repo as offers
from careeros_api.offers.schemas import (
    AcceptIn,
    ContractListOut,
    ContractOut,
    ContractPatch,
    ExtensionIn,
    ReminderListOut,
    ReminderOut,
)
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, UndoWindowPassedError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.platform.versions import check_version

UNDO_MINUTES = 30
_COLUMNS = sql.SQL(
    "id, offer_id, application_id, client, vendor_chain, rate_history, start_date, end_date,"
    " status, net_days, stage_before, undo_until, created_at, end_reason, version,"
    " coalesce((SELECT jsonb_agg(jsonb_build_object('id', e.id, 'end_date', e.end_date,"
    " 'rate_amount', e.rate_amount, 'from_date', e.from_date, 'created_at', e.created_at)"
    " ORDER BY e.created_at, e.id) FROM contract_extensions e"
    " WHERE e.workspace_id = contracts.workspace_id AND e.contract_id = contracts.id), '[]')"
    " AS extensions"
)


def add_months(day: date, months: int) -> date:
    """31 Jan + 1 month = 28 Feb (or 29): the last day when the month is shorter."""
    year, month = divmod(day.month - 1 + months, 12)
    year += day.year
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _out(row: dict[str, Any]) -> ContractOut:
    open_undo = row["undo_until"] > datetime.now(UTC)
    return ContractOut.model_validate(
        row | {"undo_until": row["undo_until"] if open_undo else None}
    )


async def _select(
    conn: AsyncConnection,
    workspace_id: UUID,
    where: str,
    params: tuple[Any, ...],
    tail: str = "",
) -> list[dict[str, Any]]:
    """where and tail are fixed SQL from this module, never user text; values go in params."""
    query = sql.SQL("SELECT {} FROM contracts WHERE workspace_id = %s AND {} {}").format(
        _COLUMNS,
        sql.SQL(where),
        sql.SQL(tail),
    )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (workspace_id, *params))
        return await cur.fetchall()


async def _locked_offer(
    conn: AsyncConnection, workspace_id: UUID, offer_id: UUID
) -> dict[str, Any]:
    """Locks the offer, so two accepts or an accept and an undo never run at once."""
    await conn.execute(
        "SELECT 1 FROM offers WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, offer_id),
    )
    rows = await offers.select(conn, workspace_id, [offer_id])
    if not rows:
        raise NotFoundError
    return rows[0]


async def _move(
    conn: AsyncConnection,
    workspace_id: UUID,
    application_id: UUID,
    stage: str,
    only_from: str | None = None,
) -> str | None:
    """Moves the application through the tracker; returns the stage it had before, or None.
    With only_from, it moves only while the application is still at that stage."""
    cur = await conn.execute(
        "SELECT stage, version FROM applications WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, application_id),
    )
    row = await cur.fetchone()
    if row is None or (only_from is not None and row[0] != only_from):
        return None
    result = await tracker.change_stage(conn, workspace_id, application_id, row[1], stage)
    return str(row[0]) if result == "changed" else None


async def accept(
    pool: AsyncConnectionPool, who: Principal, offer_id: UUID, wanted: AcceptIn
) -> tuple[ContractOut, bool]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        offer = await _locked_offer(conn, who.workspace_id, offer_id)
        earlier = await _select(conn, who.workspace_id, "offer_id = %s", (offer_id,))
        if earlier:
            return _out(earlier[0]), False
        start = wanted.start_date or offer["start_date"]
        end = wanted.end_date or (
            add_months(start, offer["duration_months"])
            if start and offer["duration_months"]
            else None
        )
        if start and end and end < start:
            raise rates.FieldError(
                ["body", "end_date"], "The end date must be on or after the start date."
            )
        stage_before = (
            await _move(conn, who.workspace_id, offer["application_id"], "accepted")
            if offer["application_id"]
            else None
        )
        rate = {
            "amount": str(offer["rate_amount"]),
            "currency": offer["rate_currency"],
            "period": "year" if offer["tax_term"] == "salary" else "hour",
            "tax_term": offer["tax_term"],
            "from_date": start.isoformat() if start else None,
        }
        await conn.execute(
            "INSERT INTO contracts (workspace_id, user_id, offer_id, application_id, client,"
            " vendor_chain, rate_history, start_date, end_date, net_days, stage_before, undo_until)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                who.workspace_id,
                who.user_id,
                offer_id,
                offer["application_id"],
                offer["end_client"],
                offer["vendor_chain"],
                Jsonb([rate]),
                start,
                end,
                offer["net_days"],
                stage_before,
                datetime.now(UTC) + timedelta(minutes=UNDO_MINUTES),
            ),
        )
        made = await _select(conn, who.workspace_id, "offer_id = %s", (offer_id,))
    return _out(made[0]), True


async def undo(pool: AsyncConnectionPool, who: Principal, offer_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _locked_offer(conn, who.workspace_id, offer_id)
        found = await _select(conn, who.workspace_id, "offer_id = %s", (offer_id,))
        if not found:
            raise NotFoundError
        contract = found[0]
        if contract["undo_until"] <= datetime.now(UTC):
            raise UndoWindowPassedError
        if contract["application_id"] and contract["stage_before"]:
            # A move the person made since the accept is theirs; the undo never reverts it.
            await _move(
                conn,
                who.workspace_id,
                contract["application_id"],
                contract["stage_before"],
                only_from="accepted",
            )
        await conn.execute(
            "DELETE FROM contracts WHERE workspace_id = %s AND id = %s",
            (who.workspace_id, contract["id"]),
        )


async def get_contract(pool: AsyncConnectionPool, who: Principal, contract_id: UUID) -> ContractOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _select(conn, who.workspace_id, "id = %s", (contract_id,))
    if not rows:
        raise NotFoundError
    return _out(rows[0])


async def list_contracts(
    pool: AsyncConnectionPool,
    who: Principal,
    cursor: str | None,
    limit: int,
    application_ids: list[UUID] | None = None,
) -> ContractListOut:
    after = read_cursor(cursor) if cursor else None
    where, params = ("(created_at, id) < (%s, %s)", after) if after else ("true", ())
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _select(
            conn,
            who.workspace_id,
            where,
            (*params, application_ids, application_ids, limit + 1),
            " AND (%s::uuid[] IS NULL OR application_id = ANY(%s))"
            " ORDER BY created_at DESC, id DESC LIMIT %s",
        )
    last = rows[limit - 1] if len(rows) > limit else None
    return ContractListOut(
        items=[_out(r) for r in rows[:limit]],
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


# Statuses after which a contract is over: no extensions, no reminders.
OVER_STATUSES = ("ended", "cut_early", "converted")
_OVER = OVER_STATUSES
Days = Literal[60, 45, 30, 0]
REMINDER_DAYS: tuple[Days, ...] = (60, 45, 30, 0)
DEFAULT_WINDOW_DAYS = 60


def reminder_dates(end: date) -> list[tuple[Days, date]]:
    """End 31 Mar -> 30 Jan, 14 Feb, 1 Mar and 31 Mar."""
    return [(days, end - timedelta(days=days)) for days in REMINDER_DAYS]


async def _locked(conn: AsyncConnection, workspace_id: UUID, contract_id: UUID) -> dict[str, Any]:
    await conn.execute(
        "SELECT 1 FROM contracts WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, contract_id),
    )
    rows = await _select(conn, workspace_id, "id = %s", (contract_id,))
    if not rows:
        raise NotFoundError
    return rows[0]


async def extend(
    pool: AsyncConnectionPool,
    who: Principal,
    contract_id: UUID,
    wanted: ExtensionIn,
    version: int | None = None,
) -> ContractOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await _locked(conn, who.workspace_id, contract_id)
        check_version(version, row["version"])
        if row["status"] in _OVER:
            raise rates.FieldError(["body", "end_date"], "This contract has ended.")
        if row["end_date"] is not None and wanted.end_date <= row["end_date"]:
            raise rates.FieldError(
                ["body", "end_date"], "The new end date must be after the current one."
            )
        start = row["start_date"]
        if start is not None and wanted.end_date < start:
            raise rates.FieldError(
                ["body", "end_date"], "The new end date must be on or after the start date."
            )
        from_date = wanted.from_date
        if from_date is not None and (
            (start is not None and from_date < start) or from_date > wanted.end_date
        ):
            raise rates.FieldError(
                ["body", "from_date"], "The new rate must start inside the contract's dates."
            )
        history = row["rate_history"]
        if wanted.rate_amount is not None:
            history = [
                *history,
                history[-1]
                | {
                    "amount": str(wanted.rate_amount.quantize(Decimal("0.01"))),
                    "from_date": wanted.from_date.isoformat() if wanted.from_date else None,
                },
            ]
        await conn.execute(
            "INSERT INTO contract_extensions (workspace_id, user_id, contract_id, end_date,"
            " rate_amount, from_date) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                who.workspace_id,
                who.user_id,
                contract_id,
                wanted.end_date,
                wanted.rate_amount,
                wanted.from_date,
            ),
        )
        await conn.execute(
            "UPDATE contracts SET end_date = %s, status = 'extended', rate_history = %s,"
            " version = version + 1"
            " WHERE workspace_id = %s AND id = %s",
            (wanted.end_date, Jsonb(history), who.workspace_id, contract_id),
        )
        rows = await _select(conn, who.workspace_id, "id = %s", (contract_id,))
    return _out(rows[0])


async def update(
    pool: AsyncConnectionPool,
    who: Principal,
    contract_id: UUID,
    change: ContractPatch,
    version: int | None = None,
) -> ContractOut:
    values = change.model_dump(exclude_unset=True)
    if values.get("status") is None:
        values.pop("status", None)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await _locked(conn, who.workspace_id, contract_id)
        check_version(version, row["version"])
        if values:
            sets = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
            await conn.execute(
                sql.SQL(
                    "UPDATE contracts SET {}, version = version + 1"
                    " WHERE workspace_id = %s AND id = %s"
                ).format(sets),
                (*values.values(), who.workspace_id, contract_id),
            )
        rows = await _select(conn, who.workspace_id, "id = %s", (contract_id,))
    return _out(rows[0])


def _message(client: str | None, end: date, days: int, no_extension: bool) -> str:
    name = client or "Your contract"
    when = f"{end.day} {end:%b %Y}"
    if days == 0:
        return f"{name} ends today ({when})."
    text = f"{name} ends on {when}, in {days} days. Ask 2 people for a reference."
    return text + (" No written extension yet: start applying?" if no_extension else "")


async def reminders(
    pool: AsyncConnectionPool, who: Principal, before: date | None
) -> ReminderListOut:
    today = datetime.now(UTC).date()
    until = before or today + timedelta(days=DEFAULT_WINDOW_DAYS)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _select(
            conn,
            who.workspace_id,
            "status NOT IN ('ended', 'cut_early', 'converted') AND end_date >= %s",
            (today,),
        )
    found = []
    for row in rows:
        for days, due in reminder_dates(row["end_date"]):
            if today <= due <= until:
                no_extension = days == 45 and not row["extensions"]
                found.append(
                    ReminderOut(
                        contract_id=row["id"],
                        client=row["client"],
                        end_date=row["end_date"],
                        due_on=due,
                        days_before=days,
                        no_extension=no_extension,
                        message=_message(row["client"], row["end_date"], days, no_extension),
                    )
                )
    return ReminderListOut(items=sorted(found, key=lambda r: (r.due_on, str(r.contract_id))))

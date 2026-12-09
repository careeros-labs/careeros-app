"""Accept an offer into a contract, undo it within 30 minutes, and read contracts.

The application moves through the tracker's own change_stage in the same transaction, so its
version and history stay right; the undo is a new move back, never a deleted event.
"""

import calendar
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo as tracker
from careeros_api.identity import Principal
from careeros_api.offers import rates
from careeros_api.offers import repo as offers
from careeros_api.offers.schemas import AcceptIn, ContractListOut, ContractOut
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError, UndoWindowPassedError
from careeros_api.platform.pagination import read_cursor, write_cursor

UNDO_MINUTES = 30
_COLUMNS = sql.SQL(
    "id, offer_id, application_id, client, vendor_chain, rate_history, start_date, end_date,"
    " status, net_days, stage_before, undo_until, created_at"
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
    pool: AsyncConnectionPool, who: Principal, cursor: str | None, limit: int
) -> ContractListOut:
    after = read_cursor(cursor) if cursor else None
    where, params = ("(created_at, id) < (%s, %s)", after) if after else ("true", ())
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _select(
            conn,
            who.workspace_id,
            where,
            (*params, limit + 1),
            " ORDER BY created_at DESC, id DESC LIMIT %s",
        )
    last = rows[limit - 1] if len(rows) > limit else None
    return ContractListOut(
        items=[_out(r) for r in rows[:limit]],
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )

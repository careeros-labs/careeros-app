"""Work permit clocks. An end date is stored only with the person's explicit OK, sealed with their
own key; days left, the "file now" window and the 90-day re-confirm are worked out on read from
rules/status_clocks.json. General information, never a decision about anyone's case."""

import json
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConsentRequiredError, NotFoundError
from careeros_api.status.schemas import StatusClock, StatusDateIn, StatusKind, StatusOut

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "status_clocks.json"


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


def rules_may_have_changed(checked: date, today: date) -> bool:
    review_days: int = rules()["review_days"]
    return (today - checked).days > review_days


def _ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to("status_dates", "ends_on_enc", who.workspace_id, who.user_id, row_id)


def _clock(row: dict[str, Any], ends_on: date, today: date, now: datetime) -> StatusClock:
    rule = rules()["clocks"][row["kind"]]
    days_left = (ends_on - today).days
    window = rule["act_from_days"]
    acting = window is not None and 0 <= days_left <= window
    return StatusClock(
        id=row["id"],
        kind=row["kind"],
        label=rule["label"],
        ends_on=ends_on,
        days_left=days_left,
        act=rule["act"] if acting else None,
        source=rule["source"],
        needs_confirm=row["confirmed_at"] <= now - timedelta(days=rules()["confirm_days"]),
        confirmed_at=row["confirmed_at"],
        version=row["version"],
    )


async def _rows(
    conn: AsyncConnection, who: Principal, kind: StatusKind | None = None
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, ends_on_enc, confirmed_at, version FROM status_dates"
            " WHERE workspace_id = %s AND user_id = %s AND (%s::text IS NULL OR kind = %s)",
            (who.workspace_id, who.user_id, kind, kind),
        )
        return await cur.fetchall()


async def _opened(
    conn: AsyncConnection, kek: Kek, who: Principal, rows: list[dict[str, Any]]
) -> list[StatusClock]:
    if not rows:
        return []
    dek = await crypto.data_key(conn, kek, who.user_id)
    now = datetime.now(UTC)
    out = [
        _clock(
            row,
            date.fromisoformat(
                crypto.unseal(dek, row["ends_on_enc"], _ad(who, row["id"])).decode()
            ),
            now.date(),
            now,
        )
        for row in rows
    ]
    return sorted(out, key=lambda c: (c.ends_on, c.kind))


async def status(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> StatusOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        clocks = await _opened(conn, kek, who, await _rows(conn, who))
    checked = date.fromisoformat(rules()["checked"])
    return StatusOut(
        clocks=clocks,
        checked=checked,
        rules_may_have_changed=rules_may_have_changed(checked, datetime.now(UTC).date()),
        note=rules()["note"],
    )


async def put(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, kind: StatusKind, body: StatusDateIn
) -> StatusClock:
    """Saving again replaces the date and counts as confirming it."""
    if not body.consent:
        raise ConsentRequiredError(field="consent")
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        had_any = bool(await _rows(conn, who))
        cur = await conn.execute(
            "SELECT id FROM status_dates WHERE workspace_id = %s AND user_id = %s AND kind = %s"
            " FOR UPDATE",
            (who.workspace_id, who.user_id, kind),
        )
        found = await cur.fetchone()
        row_id = found[0] if found else uuid7()
        dek = await crypto.data_key(conn, kek, who.user_id)
        sealed = crypto.seal(dek, body.ends_on.isoformat().encode(), _ad(who, row_id))
        if found:
            await conn.execute(
                "UPDATE status_dates SET ends_on_enc = %s, confirmed_at = now(),"
                " version = version + 1 WHERE workspace_id = %s AND id = %s",
                (sealed, who.workspace_id, row_id),
            )
        else:
            await conn.execute(
                "INSERT INTO status_dates (id, workspace_id, user_id, kind, ends_on_enc)"
                " VALUES (%s, %s, %s, %s, %s)",
                (row_id, who.workspace_id, who.user_id, kind, sealed),
            )
        clock = (await _opened(conn, kek, who, await _rows(conn, who, kind)))[0]
    if not had_any:
        await _log(who, "consent.given", row_id)
    return clock


async def delete(pool: AsyncConnectionPool, who: Principal, kind: StatusKind | None) -> None:
    """One kind, or every date (kind None): deleting all takes the OK back."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "DELETE FROM status_dates WHERE workspace_id = %s AND user_id = %s"
            " AND (%s::text IS NULL OR kind = %s) RETURNING id",
            (who.workspace_id, who.user_id, kind, kind),
        )
        gone = await cur.fetchall()
        left = await _rows(conn, who)
    if kind is not None and not gone:
        raise NotFoundError
    if gone and not left:
        await _log(who, "consent.withdrawn", gone[0][0])


async def _log(who: Principal, action: str, row_id: UUID) -> None:
    await legal_log.record(
        action,
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="status_dates",
        object_id=row_id,
    )


def days_without_work(
    opt_start: date,
    today: date,
    worked: list[tuple[date, date]],
    sevis: tuple[int, date] | None = None,
) -> int:
    """Days on OPT without a job, counting the start day as day 1 (book: day 90 of an OPT that
    starts 1 Jun 2027 is 29 Aug 2027). A count the person typed from their DSO (days, as of a
    date) wins: only the days after it are added. Overlapping work counts once."""
    first = opt_start if sevis is None else max(opt_start, sevis[1] + timedelta(days=1))
    base = 0 if sevis is None else sevis[0]
    # shortcut: one step per day; at most a few hundred days per person.
    count = 0
    day = first
    while day <= today:
        if not any(start <= day <= end for start, end in worked):
            count += 1
        day += timedelta(days=1)
    return base + count

"""Kill switches (CO-AUTO-16): global, per ATS, per person. A switch only ever stops submitting;
nothing here sends anything. `blocked` is asked right before a submit step; `record_attempt` is
how a try's outcome (sent, captcha, 403, 429) reaches the rate check that trips an ATS."""

import re
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.autopilot.schemas import SwitchOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

Outcome = Literal["sent", "captcha", "http_403", "http_429"]
RATE_LIMIT = 0.02  # more than 2% of an hour's tries blocked: pause that ATS for everyone
# shortcut: below 50 tries in the hour one CAPTCHA is 2%+ by luck; raise or make it per-ATS when
# real traffic shows what a quiet ATS looks like.
MIN_TRIES = 50
_ORDER = {"global": 0, "ats": 1, "user": 2}
_SELECT = "SELECT scope, key, paused, reason, tripped_at, automatic FROM kill_switches"


def ats_key(raw: str) -> str:
    """A source name as the table's key (^[a-z0-9_-]{1,60}$): "Greenhouse.io" -> "greenhouse-io"."""
    return re.sub(r"[^a-z0-9_-]", "-", raw.lower())[:60] or "other"


async def blocked(conn: AsyncConnection, user_id: UUID, ats: str) -> str | None:
    """A plain sentence when this person may not submit to this ATS now, else None."""
    ats = ats_key(ats) if ats else ""  # "" = no ATS yet: only global and personal switches
    cur = await conn.execute(
        _SELECT + " WHERE paused AND"
        " ((scope = 'global') OR (scope = 'ats' AND key = %s) OR (scope = 'user' AND key = %s))",
        (ats, str(user_id)),
    )
    rows = sorted(await cur.fetchall(), key=lambda row: _ORDER[row[0]])
    if not rows:
        return None
    scope, _, _, reason, _, _ = rows[0]
    if scope == "user":
        return "Paused: you paused your autopilot. Turn it back on to continue."
    what = "Submitting" if scope == "global" else ats.capitalize()
    return f"Paused: {what} is paused for everyone ({reason})."


async def set_switch(
    conn: AsyncConnection,
    scope: str,
    key: str,
    paused: bool,
    reason: str,
    *,
    automatic: bool,
    user_id: UUID | None = None,
) -> bool:
    """Saves the switch; True when it just went from off (or absent) to paused."""
    cur = await conn.execute(
        "SELECT paused FROM kill_switches WHERE scope = %s AND key = %s", (scope, key)
    )
    before = await cur.fetchone()
    await conn.execute(
        "INSERT INTO kill_switches (scope, key, user_id, paused, reason, automatic)"
        " VALUES (%s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (scope, key) DO UPDATE SET paused = EXCLUDED.paused,"
        "  reason = EXCLUDED.reason, automatic = EXCLUDED.automatic, tripped_at = now()",
        (scope, key, user_id, paused, reason, automatic),
    )
    return paused and not (before is not None and before[0])


async def record_attempt(conn: AsyncConnection, ats: str, outcome: Outcome) -> bool:
    """Counts one try. A blocked outcome that pushes the last hour's rate over 2% (at least
    MIN_TRIES tries) pauses that ATS for everyone and writes one activity row; True if it did."""
    ats = ats_key(ats)
    await conn.execute("INSERT INTO submit_attempts (ats, outcome) VALUES (%s, %s)", (ats, outcome))
    if outcome == "sent":
        return False
    cur = await conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE outcome <> 'sent') FROM submit_attempts"
        " WHERE ats = %s AND at > now() - interval '1 hour'",
        (ats,),
    )
    total, bad = (await cur.fetchone()) or (0, 0)
    if total < MIN_TRIES or bad / total <= RATE_LIMIT:
        return False
    why = f"{bad} of {total:,} = {bad / total:.1%} CAPTCHAs or blocks in the last hour"
    if not await set_switch(conn, "ats", ats, True, why, automatic=True):
        return False
    await activity.record(
        conn, "autopilot.kill_switch_trip", data={"scope": "ats", "key": ats, "reason": why}
    )
    return True


async def _one(conn: AsyncConnection, scope: str, key: str) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_SELECT + " WHERE scope = %s AND key = %s", (scope, key))
        return await cur.fetchone()


async def list_switches(pool: AsyncConnectionPool, who: Principal) -> list[SwitchOut]:
    """The team's switches (global and per ATS), never a person's own."""
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(_SELECT + " WHERE user_id IS NULL ORDER BY scope, key")
        return [SwitchOut(**row) for row in await cur.fetchall()]


async def put_team_switch(
    pool: AsyncConnectionPool, who: Principal, scope: str, key: str, paused: bool, reason: str
) -> SwitchOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await set_switch(conn, scope, key, paused, reason, automatic=False)
        return SwitchOut(**(await _one(conn, scope, key) or {}))


async def put_my_switch(pool: AsyncConnectionPool, who: Principal, paused: bool) -> SwitchOut:
    me = str(who.user_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        why = "you paused it" if paused else "you turned it back on"
        await set_switch(conn, "user", me, paused, why, automatic=False, user_id=who.user_id)
        return SwitchOut(**(await _one(conn, "user", me) or {}))


async def my_switch(pool: AsyncConnectionPool, who: Principal) -> dict[str, Any] | None:
    """For the account export."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await _one(conn, "user", str(who.user_id))
    return None if row is None else SwitchOut(**row).model_dump(mode="json")

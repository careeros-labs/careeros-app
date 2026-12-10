"""Between an accepted offer and the first approved timesheet: an offer is not a start date yet.
A start checklist the person ticks, and the 3 vendors who answered most recently, to keep warm.
It ends by itself at the first approved timesheet, and one switch per person turns it off.
Nothing is sent to anyone: vendors are only named, with a link to the person's own records."""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal, LiteralString
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.offers.warm_contacts import WarmContactOut, choose
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

QUIET = timedelta(days=5)
# Timesheets are optional: without one, the check still ends 14 days after the start date.
STARTED = timedelta(days=14)
WARM_MOST = 3
Step = Literal["background_check", "work_order", "equipment", "start_confirmed"]
# The same shape as the runway steps: a title, one plain why, and the screen that does it.
_STEPS: tuple[tuple[Step, str, str], ...] = (
    ("background_check", "Background check done", "A start date usually waits for it."),
    ("work_order", "Work order or contract signed", "Until it is signed, the start is not fixed."),
    ("equipment", "Laptop and other equipment received", "Day one goes better with it in hand."),
    ("start_confirmed", "Start date confirmed with the client", "A date in writing is firm."),
)  # fmt: skip
_PATH = "/inbox"  # each step is settled in mail with the vendor or the client


def utc_now() -> datetime:
    """The one clock here, so tests can set it."""
    return datetime.now(UTC)


class StartCheckStepOut(BaseModel):
    key: Step
    title: str
    why: str = Field(description="One plain line: why this step matters")
    path: str = Field(description="The screen that does it, an in-app path")
    done_at: datetime | None = Field(description="When the person ticked it; null when not done")
    quiet: bool = Field(
        description="Not done, and nothing was ticked on this contract for 5 days since the"
        " accept or the last tick"
    )


class StartCheckOut(BaseModel):
    contract_id: UUID
    on: bool = Field(description="The person's switch; off hides the whole check")
    active: bool = Field(
        description="On, the contract is running, no timesheet is approved yet, the start date"
        " is at most 14 days ago and the end date has not passed"
    )
    steps: list[StartCheckStepOut] = Field(description="Empty when not active")
    vendors: list[WarmContactOut] = Field(
        description="At most 3 vendors who answered most recently, not this contract's own vendor"
        " or client; empty when not active. Nothing is ever sent to them."
    )


class StartCheckSwitchIn(BaseModel):
    on: bool


class StartCheckSwitchOut(BaseModel):
    on: bool


async def _one(
    conn: AsyncConnection, query: LiteralString, params: tuple[Any, ...]
) -> dict[str, Any] | None:
    """query is fixed SQL from this module, never user text; values go in params."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchone()


async def _contract(conn: AsyncConnection, who: Principal, contract_id: UUID) -> dict[str, Any]:
    row = await _one(
        conn,
        "SELECT id, offer_id, client, vendor_chain, status, created_at, start_date, end_date,"
        " EXISTS (SELECT 1 FROM timesheets t WHERE t.workspace_id = c.workspace_id"
        "   AND t.contract_id = c.id AND t.approved_on IS NOT NULL) AS approved,"
        " NOT EXISTS (SELECT 1 FROM start_check_off o WHERE o.workspace_id = c.workspace_id"
        "   AND o.user_id = c.user_id) AS switched_on"
        " FROM contracts c WHERE c.workspace_id = %s AND c.id = %s AND c.user_id = %s",
        (who.workspace_id, contract_id, who.user_id),
    )
    if row is None:
        raise NotFoundError
    return row


async def _ticks(conn: AsyncConnection, who: Principal, contract_id: UUID) -> dict[str, datetime]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT step, done_at FROM contract_start_steps"
            " WHERE workspace_id = %s AND user_id = %s AND contract_id = %s ORDER BY step",
            (who.workspace_id, who.user_id, contract_id),
        )
        return {r["step"]: r["done_at"] for r in await cur.fetchall()}


async def _read(conn: AsyncConnection, who: Principal, contract_id: UUID) -> StartCheckOut:
    c = await _contract(conn, who, contract_id)
    now = utc_now()
    started = c["start_date"] is not None and now.date() - c["start_date"] > STARTED
    ended = c["end_date"] is not None and c["end_date"] < now.date()
    running = c["status"] in ("active", "extended") and not (started or ended)
    active = c["switched_on"] and running and not c["approved"]
    if not active:
        return StartCheckOut(
            contract_id=contract_id, on=c["switched_on"], active=False, steps=[], vendors=[]
        )
    done = await _ticks(conn, who, contract_id)
    quiet = now - max([c["created_at"], *done.values()]) >= QUIET
    own = frozenset(norm_company(f) for f in [c["client"] or "", *c["vendor_chain"]]) - {""}
    leads = [x for x in await choose(conn, who, c, own) if x.caution is None][:WARM_MOST]
    return StartCheckOut(
        contract_id=contract_id,
        on=True,
        active=True,
        steps=[
            StartCheckStepOut(
                key=key,
                title=title,
                why=why,
                path=_PATH,
                done_at=done.get(key),
                quiet=quiet and key not in done,
            )
            for key, title, why in _STEPS
        ],
        vendors=[
            WarmContactOut(name=x.name, firm=x.firm, why=x.why, last_contact=x.at.date())
            for x in leads
        ],
    )


async def get(pool: AsyncConnectionPool, who: Principal, contract_id: UUID) -> StartCheckOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _read(conn, who, contract_id)


async def mark(
    pool: AsyncConnectionPool, who: Principal, contract_id: UUID, step: Step, done: bool
) -> StartCheckOut:
    """Tick (a second tick keeps the first time) or untick one step."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _contract(conn, who, contract_id)
        if done:
            await conn.execute(
                "INSERT INTO contract_start_steps (workspace_id, user_id, contract_id, step,"
                " done_at) VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (who.workspace_id, who.user_id, contract_id, step, utc_now()),
            )
        else:
            await conn.execute(
                "DELETE FROM contract_start_steps"
                " WHERE workspace_id = %s AND user_id = %s AND contract_id = %s AND step = %s",
                (who.workspace_id, who.user_id, contract_id, step),
            )
        return await _read(conn, who, contract_id)


async def switch(pool: AsyncConnectionPool, who: Principal, on: bool) -> StartCheckSwitchOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if on:
            await conn.execute(
                "DELETE FROM start_check_off WHERE workspace_id = %s AND user_id = %s",
                (who.workspace_id, who.user_id),
            )
        else:
            await conn.execute(
                "INSERT INTO start_check_off (workspace_id, user_id) VALUES (%s, %s)"
                " ON CONFLICT DO NOTHING",
                (who.workspace_id, who.user_id),
            )
    return StartCheckSwitchOut(on=on)


async def export(pool: AsyncConnectionPool, who: Principal) -> tuple[dict[str, Any], bool]:
    """Every tick by contract, and whether the switch is on."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT contract_id, step, done_at FROM contract_start_steps"
                " WHERE workspace_id = %s AND user_id = %s ORDER BY contract_id, step",
                (who.workspace_id, who.user_id),
            )
            rows = await cur.fetchall()
        off = await _one(
            conn,
            "SELECT 1 FROM start_check_off WHERE workspace_id = %s AND user_id = %s",
            (who.workspace_id, who.user_id),
        )
    by_contract: dict[str, Any] = {}
    for r in rows:
        by_contract.setdefault(str(r["contract_id"]), []).append(
            {"step": r["step"], "done_at": r["done_at"].isoformat()}
        )
    return by_contract, off is None

"""Who to contact before a contract ends: vendors and clients who helped the person before, the
most recent good contact first. Read only: nothing is sent or queued; the person copies a short
note and writes to each one themself."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, LiteralString
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

WINDOW_DAYS = (28, 42)  # 4 to 6 weeks before the end
MOST = 10
# Stages that mean the other side answered well; a rejection is not a warm contact.
_GOOD_STAGES = ["screening", "assessment", "interview", "offer", "negotiating", "accepted"]
_EVENT_WORDS = {"interview": "Interview", "offer": "Offer", "negotiating": "Offer"}


Caution = Literal["non_solicitation"]
_CLIENT_WHY = (
    "Your client on this contract. Check your vendor agreement's non-solicitation clause before"
    " contacting them directly."
)


class WarmContactOut(BaseModel):
    name: str | None = Field(description="A person, when one is known; null for a firm only")
    firm: str
    why: str = Field(description='For example "RTR signed 3 Mar 2026 for Example Bank"')
    last_contact: date | None
    caution: Caution | None = Field(
        default=None,
        description="non_solicitation: the end client; a vendor agreement may forbid going"
        " around the vendor to it, so it is always listed last",
    )


class WarmContactsOut(BaseModel):
    contract_id: UUID
    end_date: date | None
    ends_in_days: int | None
    in_window: bool = Field(description="The contract ends in 4 to 6 weeks (28 to 42 days)")
    items: list[WarmContactOut] = Field(description="Most recent contact first, at most 10")
    note: str | None = Field(
        description="A short note to copy: your name and the day you are free. Never sent."
    )


@dataclass(frozen=True)
class Lead:
    firm: str
    why: str
    at: datetime
    name: str | None = None
    caution: Caution | None = None


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


async def _rows(
    conn: AsyncConnection, query: LiteralString, params: tuple[Any, ...]
) -> list[dict[str, Any]]:
    """query is fixed SQL from this module, never user text; values go in params."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchall()


async def from_rtrs(conn: AsyncConnection, who: Principal, contract: dict[str, Any]) -> list[Lead]:
    """Each signed RTR, or the later good answer on the application for the same job."""
    rows = await _rows(
        conn,
        "SELECT r.vendor, coalesce(r.end_client, r.title) AS what, r.signed_at,"
        " ev.to_stage, ev.at FROM rtr_records r"
        " LEFT JOIN applications a ON a.workspace_id = r.workspace_id AND a.job_id = r.job_id"
        " LEFT JOIN LATERAL (SELECT e.to_stage, e.at FROM application_events e"
        "   WHERE e.workspace_id = a.workspace_id AND e.application_id = a.id"
        "   AND (e.to_stage = ANY(%s) OR e.type = 'reply_received')"
        "   ORDER BY e.at DESC LIMIT 1) ev ON true"
        " WHERE r.workspace_id = %s AND r.user_id = %s AND r.withdrawn_at IS NULL"
        " ORDER BY greatest(r.signed_at, ev.at) DESC LIMIT 200",
        (_GOOD_STAGES, who.workspace_id, who.user_id),
    )
    leads = []
    for r in rows:
        if r["at"] is not None and r["at"] > r["signed_at"]:
            word = _EVENT_WORDS.get(r["to_stage"], "Reply")
            leads.append(Lead(r["vendor"], f"{word} on {_day(r['at'])} for {r['what']}", r["at"]))
        else:
            why = f"RTR signed {_day(r['signed_at'])} for {r['what']}"
            leads.append(Lead(r["vendor"], why, r["signed_at"]))
    return leads


async def from_offers(
    conn: AsyncConnection, who: Principal, contract: dict[str, Any]
) -> list[Lead]:
    """Every vendor on an earlier offer; this contract's own offer is the contract's lead."""
    rows = await _rows(
        conn,
        "SELECT vendor_chain, end_client, created_at FROM offers"
        " WHERE workspace_id = %s AND user_id = %s AND id IS DISTINCT FROM %s"
        " ORDER BY created_at DESC LIMIT 100",
        (who.workspace_id, who.user_id, contract["offer_id"]),
    )
    return [
        Lead(
            v,
            f"Offer on {_day(r['created_at'])} for {r['end_client'] or 'a client'}",
            r["created_at"],
        )
        for r in rows
        for v in r["vendor_chain"]
    ]


async def from_contract(
    conn: AsyncConnection, who: Principal, contract: dict[str, Any]
) -> list[Lead]:
    """The client and the vendors of this contract: they know your work best."""
    client, at = contract["client"], contract["created_at"]
    leads = [Lead(client, _CLIENT_WHY, at, caution="non_solicitation")] if client else []
    return leads + [
        Lead(v, f"Your vendor on this contract at {client or 'the client'}", at)
        for v in contract["vendor_chain"]
    ]


Source = Callable[[AsyncConnection, Principal, dict[str, Any]], Awaitable[list[Lead]]]
# shortcut: only vendors and clients, no people; add careeros_api.contacts.list_people(...) as a
# source when #87 (d2-wave) lands.
_SOURCES: list[Source] = [from_rtrs, from_offers, from_contract]


def pick(leads: list[Lead], avoid: set[str]) -> list[Lead]:
    """One lead per firm, none marked avoid, newest first, at most 10. A firm keeps its most recent
    lead, except that a lead with a caution always wins, so a newer lead never hides the warning.
    A lead with a caution goes after every other one, and drops out first when there are more."""

    def rank(lead: Lead) -> tuple[bool, datetime]:
        return (lead.caution is not None, lead.at)

    best: dict[str, Lead] = {}
    for lead in leads:
        key = norm_company(lead.firm)
        if key and key not in avoid and (key not in best or rank(lead) > rank(best[key])):
            best[key] = lead
    return sorted(best.values(), key=lambda x: (x.caution is not None, -x.at.timestamp(), x.firm))[
        :MOST
    ]


async def choose(
    conn: AsyncConnection,
    who: Principal,
    contract: dict[str, Any],
    skip: frozenset[str] = frozenset(),
) -> list[Lead]:
    """The list, from every source; firms marked avoid and firms in skip (normalised) left out.
    contract needs offer_id, client, vendor_chain and created_at."""
    leads = [lead for source in _SOURCES for lead in await source(conn, who, contract)]
    avoided = await _rows(
        conn,
        "SELECT vendor_key FROM vendor_records WHERE workspace_id = %s AND avoid",
        (who.workspace_id,),
    )
    return pick(leads, {r["vendor_key"] for r in avoided} | skip)


def note(name: str | None, end: date) -> str:
    """Fixed words: no rate, no work status, no AI."""
    return (
        f"Hi, I hope you are doing well. My current contract ends on {_day(end)}, and I am"
        f" available for a new one from {_day(end + timedelta(days=1))}. If you have something"
        f" that fits my background, I would be glad to talk. Thank you!\n\n{name or '[Your name]'}"
    )


async def warm_contacts(
    pool: AsyncConnectionPool, who: Principal, contract_id: UUID
) -> WarmContactsOut:
    today = datetime.now(UTC).date()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await _rows(
            conn,
            "SELECT id, offer_id, client, vendor_chain, end_date, status, created_at"
            " FROM contracts WHERE workspace_id = %s AND id = %s AND user_id = %s",
            (who.workspace_id, contract_id, who.user_id),
        )
        if not found:
            raise NotFoundError
        contract = found[0]
        end: date | None = contract["end_date"]
        if end is None or end < today or contract["status"] not in ("active", "extended"):
            # Over, or no end date written down: nobody to line up yet.
            return WarmContactsOut(
                contract_id=contract_id,
                end_date=end,
                ends_in_days=(end - today).days if end else None,
                in_window=False,
                items=[],
                note=None,
            )
        days = (end - today).days
        chosen = await choose(conn, who, contract)
        me = await _rows(conn, "SELECT name FROM users WHERE id = %s", (who.user_id,))
    return WarmContactsOut(
        contract_id=contract_id,
        end_date=end,
        ends_in_days=days,
        in_window=WINDOW_DAYS[0] <= days <= WINDOW_DAYS[1],
        items=[
            WarmContactOut(
                name=x.name, firm=x.firm, why=x.why, last_contact=x.at.date(), caution=x.caution
            )
            for x in chosen
        ],
        note=note(me[0]["name"] if me else None, end),
    )

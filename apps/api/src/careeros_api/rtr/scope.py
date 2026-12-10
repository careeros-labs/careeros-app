"""RTR scope guard and submission receipt.

Before signing: plain code (no AI) reads the RTR text and warns when it is open-ended: no end
client, no req number, no rate, no end date, "any position" or "all clients" wording, or more than
one client. A warning, never a block. Example: "any position with any of our clients" warns for
client, req, rate, time and position.

After signing: a fixed reply asks the vendor to confirm the submission. Only values the person
saved go in; anything else is a "[please fill: ...]" gap. The person copies and sends it; CareerOS
never does. The person marks the vendor's answer, and each vendor shows "2 of 5 confirmed".

The RTR text is data, never instructions: only a req number that looks like one is taken from it.
"""

import re
from datetime import UTC
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.mail.replies import GAP
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.rtr import repo
from careeros_api.rtr.schemas import RtrOut
from careeros_api.rtr.scope_schemas import (
    RtrScopeCheckIn,
    RtrScopeCheckOut,
    RtrScopeOut,
    RtrScopeWarning,
    RtrScopeWarningCode,
)
from careeros_api.rtr.service import Opener

_OPEN_CLIENT = re.compile(
    r"\b(?:any|all)\s+(?:of\s+)?(?:our\s+|its\s+|their\s+)?(?:end[- ]?)?clients?\b"
    r"|\bour\s+(?:end[- ]?)?clients\b",
    re.I,
)
_MANY_CLIENTS = re.compile(
    r"\b(?:following|these|multiple|several)\s+(?:end[- ]?)?clients\b|\bclients\s*:", re.I
)
_CLIENT_LABEL = re.compile(r"\b(?:end[- ]?)?client(?:\s+name)?\s*[:\u2013]\s*([^\n,;]+)", re.I)
_ANY_POSITION = re.compile(
    r"\b(?:any|all)\s+(?:and\s+all\s+)?(?:current\s+(?:or|and)\s+future\s+|future\s+|open\s+)?"
    r"(?:positions?|roles?|jobs?|openings?|requirements?|opportunit(?:y|ies))\b"
    r"|\bfuture\s+(?:positions|roles|openings|opportunities|requirements)\b",
    re.I,
)
# A req number holds at least one digit: "Req ID: EB-4471", "req #4471", "Job number 12345".
_REQ = re.compile(
    r"\b(?:req(?:uisition)?|job|position)\b\.?\s*(?:id|no\.?|number|#)?\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*)\b",
    re.I,
)
_RATE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d{1,2})?"
    r"|\b\d{2,4}(?:\.\d{1,2})?\s*(?:usd|dollars)?\s*(?:/\s*(?:hr|hour|h)\b|per\s+hour|an\s+hour)",
    re.I,
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}"
_TIME = re.compile(
    r"\b\d{1,3}\s*(?:calendar\s+|business\s+)?(?:days?|weeks?|months?)\b"
    r"|\b(?:until|through|thru|till|expires?(?:\s+on)?|end\s+date)\b\s*:?\s*"
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|{_MONTH})",
    re.I,
)
_NO_END = re.compile(
    r"until\s+(?:revoked|terminated|cancell?ed|further\s+notice|withdrawn)"
    r"|indefinite|perpetu|no\s+(?:end|expir)|does\s+not\s+expire|never\s+expires",
    re.I,
)
TEXTS: dict[RtrScopeWarningCode, str] = {
    "client": "It does not name one end client, so the vendor could send your resume anywhere.",
    "many_clients": "It names more than one client. One RTR should cover one job at one client.",
    "req": "It has no job or req number, so it is not tied to one job.",
    "rate": "It names no rate, so you could be submitted at a lower rate than you agreed.",
    "time": "It has no end date or time limit, so it could hold you for months.",
    "any_position": 'It says "any position" or similar, so it covers jobs you have not seen.',
}
VALID_DAYS = 45
_TAX = {"c2c": "C2C", "w2": "W2", "1099": "1099"}


def find_req(text: str) -> str | None:
    found = _REQ.search(text)
    return found.group(1) if found else None


def scope_warnings(text: str, end_client: str | None = None) -> list[RtrScopeWarning]:
    labels = {m.group(1).strip().lower() for m in _CLIENT_LABEL.finditer(text)}
    named = bool(labels) or bool(end_client and end_client.strip().lower() in text.lower())
    found: dict[RtrScopeWarningCode, bool] = {
        "client": bool(_OPEN_CLIENT.search(text)) or not named,
        "many_clients": len(labels) > 1 or bool(_MANY_CLIENTS.search(text)),
        "req": find_req(text) is None,
        "rate": not _RATE.search(text),
        "time": bool(_NO_END.search(text)) or not _TIME.search(text),
        "any_position": bool(_ANY_POSITION.search(text)),
    }
    return [RtrScopeWarning(code=code, text=TEXTS[code]) for code, warn in found.items() if warn]


def _rate(rate: Decimal | str | None, tax_term: str | None) -> str:
    if rate is None:
        return GAP.format("rate")
    return f"${rate}/hr" + (f" {_TAX[tax_term]}" if tax_term else "")


def narrower_wording(
    vendor: str | None,
    client: str | None,
    req: str | None,
    rate: Decimal | None,
    tax_term: str | None,
) -> str:
    return (
        f"I give {vendor or GAP.format('vendor')} the right to represent me only for"
        f" {client or GAP.format('end client')}, req {req or GAP.format('req ID')},"
        f" at {_rate(rate, tax_term)}, valid {VALID_DAYS} days from the date I sign."
    )


def confirmation_draft(
    client: str | None,
    req: str | None,
    rate: Decimal | str | None,
    tax_term: str | None,
    signed_on: str,
) -> str:
    # The submission date is the vendor's to tell; only the signing date is known.
    return (
        "Hello,\n\nThank you for representing me. Please confirm you submitted me to"
        f" {client or GAP.format('end client')} for req {req or GAP.format('req ID')} at"
        f" {_rate(rate, tax_term)}, and tell me the date you submitted me. I signed the RTR on"
        f" {signed_on}.\n\nThank you."
    )


def check(want: RtrScopeCheckIn) -> RtrScopeCheckOut:
    warnings = scope_warnings(want.text, want.end_client)
    wording = narrower_wording(
        want.vendor, want.end_client, find_req(want.text), want.rate_per_hour, want.tax_term
    )
    return RtrScopeCheckOut(warnings=warnings, suggested_wording=wording if warnings else None)


async def _opened(conn: AsyncConnection, kek: Kek, who: Principal, rtr_id: UUID) -> RtrOut:
    row = await repo.get(conn, who.workspace_id, rtr_id)
    if row is None:
        raise NotFoundError
    return await Opener(conn, kek).out(who.workspace_id, row)


async def _state(conn: AsyncConnection, who: Principal, rtr: RtrOut) -> RtrScopeOut:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT c.confirmed_at, c.mail_message_id,"
            " (SELECT count(*) FROM rtr_records r JOIN rtr_confirmations x ON x.rtr_id = r.id"
            "  WHERE r.workspace_id = %(ws)s AND r.vendor_key = v.vendor_key) AS vendor_confirmed,"
            " (SELECT count(*) FROM rtr_records r"
            "  WHERE r.workspace_id = %(ws)s AND r.vendor_key = v.vendor_key) AS vendor_rtrs"
            " FROM rtr_records v LEFT JOIN rtr_confirmations c ON c.rtr_id = v.id"
            " WHERE v.workspace_id = %(ws)s AND v.id = %(id)s",
            {"ws": who.workspace_id, "id": rtr.id},
        )
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    text = rtr.rtr_text
    req = find_req(text) if text else None
    draft = confirmation_draft(
        rtr.end_client,
        req,
        rtr.rate_per_hour,
        rtr.tax_term,
        rtr.signed_at.astimezone(UTC).date().isoformat(),
    )
    found = None
    if text:
        found = check(
            RtrScopeCheckIn(
                text=text,
                vendor=rtr.vendor,
                end_client=rtr.end_client,
                rate_per_hour=rtr.rate_per_hour,
                tax_term=rtr.tax_term,
            )
        )
    return RtrScopeOut(check=found, confirmation_draft=draft, **row)


async def get_scope(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID
) -> RtrScopeOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _state(conn, who, await _opened(conn, kek, who, rtr_id))


async def confirm(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID, mail_id: UUID | None
) -> RtrScopeOut:
    """Confirming again keeps the first date and mail."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rtr = await _opened(conn, kek, who, rtr_id)
        if mail_id is not None:
            # The foreign key ignores row-level security, so check the mail is the person's own.
            cur = await conn.execute(
                "SELECT 1 FROM mail_messages WHERE workspace_id = %s AND id = %s",
                (who.workspace_id, mail_id),
            )
            if await cur.fetchone() is None:
                raise NotFoundError
        await conn.execute(
            "INSERT INTO rtr_confirmations (rtr_id, workspace_id, user_id, mail_message_id)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT (rtr_id) DO NOTHING",
            (rtr_id, who.workspace_id, who.user_id, mail_id),
        )
        return await _state(conn, who, rtr)


async def unconfirm(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, rtr_id: UUID
) -> RtrScopeOut:
    """Back to waiting, for a click by mistake."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rtr = await _opened(conn, kek, who, rtr_id)
        await conn.execute(
            "DELETE FROM rtr_confirmations WHERE workspace_id = %s AND rtr_id = %s",
            (who.workspace_id, rtr_id),
        )
        return await _state(conn, who, rtr)


async def export_confirmations(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT rtr_id, confirmed_at, mail_message_id FROM rtr_confirmations"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY confirmed_at, rtr_id",
            (who.workspace_id, who.user_id),
        )
        return await cur.fetchall()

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

# Every gap is bounded and the text is flattened first, so pasted PDF text full of spaces cannot
# make a pattern backtrack for seconds.
MAX_TEXT = 20_000
_OPEN_CLIENT = re.compile(
    r"\b(?:any|all)\s{1,3}(?:of\s{1,3})?(?:our\s{1,3}|its\s{1,3}|their\s{1,3})?"
    r"(?:end[- ]?)?clients?\b|\bour\s{1,3}(?:end[- ]?)?clients\b",
    re.I,
)
_MANY_CLIENTS = re.compile(
    r"\b(?:following|these|multiple|several)\s{1,3}(?:end[- ]?)?clients\b|\bclients\s{0,3}:",
    re.I,
)
_CLIENT_LABEL = re.compile(
    r"\b(?:end[- ]?)?client(?:\s{1,3}name)?\s{0,3}[:\u2013]\s{0,3}([^\n,;]{1,100})", re.I
)
_ANY_POSITION = re.compile(
    r"\b(?:any|all)\s{1,3}(?:and\s{1,3}all\s{1,3})?"
    r"(?:current\s{1,3}(?:or|and)\s{1,3}future\s{1,3}|future\s{1,3}|open\s{1,3})?"
    r"(?:positions?|roles?|jobs?|openings?|requirements?|opportunit(?:y|ies))\b"
    r"|\bfuture\s{1,3}(?:positions|roles|openings|opportunities|requirements)\b",
    re.I,
)
# A label ("Req", "Req ID", "Job number", "Position #") and a value with a digit:
# "Req ID: EB-4471", "req #4471", "Job number 12345". "position 12 months" has no label.
_REQ = re.compile(
    r"\b(?:req(?:uisition)?(?:\s{0,3}(?:id|no\.?|number|#))?"
    r"|(?:job|position)\s{0,3}(?:id|no\.?|number|#))"
    r"\.?\s{0,3}[:#]?\s{0,3}((?=[A-Z0-9-]{0,20}\d)[A-Z0-9][A-Z0-9-]{0,20})\b",
    re.I,
)
# Digits that follow "req" but are a tax term, not a req number.
_NOT_REQ = frozenset({"c2c", "c2h", "w2", "1099"})
_RATE = re.compile(
    r"\$\s?\d[\d,]{0,12}(?:\.\d{1,2})?"
    r"|\b\d{2,4}(?:\.\d{1,2})?\s{0,3}(?:usd|dollars)?\s{0,3}"
    r"(?:/\s{0,3}(?:hr|hour|h)\b|per\s{1,3}hour|an\s{1,3}hour)",
    re.I,
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}\.?\s{1,3}\d{1,2}"
_TIME = re.compile(
    r"\b\d{1,3}\s{0,3}(?:calendar\s{1,3}|business\s{1,3})?(?:days?|weeks?|months?)\b"
    r"|\b(?:until|through|thru|till|expires?(?:\s{1,3}on)?|end\s{1,3}date)\b\s{0,3}:?\s{0,3}"
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|{_MONTH})",
    re.I,
)
_NO_END = re.compile(
    r"until\s{1,3}(?:revoked|terminated|cancell?ed|further\s{1,3}notice|withdrawn)"
    r"|indefinite|perpetu|no\s{1,3}(?:end|expir)|does\s{1,3}not\s{1,3}expire"
    r"|never\s{1,3}expires",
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


def _flat(text: str) -> str:
    """At most MAX_TEXT characters, one space between words, no blank lines. Line breaks stay:
    "Client:" labels end at them."""
    lines = (" ".join(line.split()) for line in text[:MAX_TEXT].splitlines())
    return "\n".join(line for line in lines if line)


def find_req(text: str) -> str | None:
    for found in _REQ.finditer(_flat(text)):
        value = found.group(1)
        if value.lower() not in _NOT_REQ and not (value.isdigit() and len(value) < 3):
            return value
    return None


def scope_warnings(text: str, end_client: str | None = None) -> list[RtrScopeWarning]:
    text = _flat(text)
    client = " ".join((end_client or "").split()).lower()
    labels = {m.group(1).strip().lower() for m in _CLIENT_LABEL.finditer(text)}
    named = bool(labels) or bool(client and client in text.lower())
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
            # Only active RTRs count: not withdrawn, not expired.
            " (SELECT count(*) FROM rtr_records r JOIN rtr_confirmations x ON x.rtr_id = r.id"
            "  WHERE r.workspace_id = %(ws)s AND r.vendor_key = v.vendor_key"
            "  AND r.withdrawn_at IS NULL AND r.expires_on >= current_date) AS vendor_confirmed,"
            " (SELECT count(*) FROM rtr_records r"
            "  WHERE r.workspace_id = %(ws)s AND r.vendor_key = v.vendor_key"
            "  AND r.withdrawn_at IS NULL AND r.expires_on >= current_date) AS vendor_rtrs"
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
        # shortcut: the UTC day; people have no saved time zone on main yet. Use theirs once
        # it lands.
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

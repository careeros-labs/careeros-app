"""The vendor screener (CO-TRUST-02): the first mail from an unknown vendor asks "Work with them?".
A vendor is its mail domain ("apexsystems.example"); the answer is private to the person.
Yes = good trust sign; No = the vendor's mail is hidden for 90 days (never deleted); Later = ask
again in 7 days."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.quality import FREE_MAIL
from careeros_api.jobs.requisitions import norm_company
from careeros_api.mailrules import registrable
from careeros_api.platform.db import scoped_tx
from careeros_api.trust.schemas import MailScreenerOut, VendorScreenOut

MUTE_DAYS = 90
LATER_DAYS = 7
DOMAIN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")

# A mail whose sender's domain is a muted vendor's domain or a sub-domain of it.
MUTED_MAIL = (
    "EXISTS (SELECT 1 FROM vendor_screens s,"
    " LATERAL (SELECT lower(substring(mail_messages.from_address"
    " FROM '@([A-Za-z0-9.-]+)[^@]*$')) AS d) x"
    " WHERE s.workspace_id = mail_messages.workspace_id AND s.user_id = mail_messages.user_id"
    " AND s.answer = 'no' AND s.muted_until > now() AND mail_messages.direction = 'received'"
    " AND (x.d = s.vendor_key OR x.d LIKE '%%.' || s.vendor_key))"
)


def mail_key(from_address: str) -> str | None:
    """The vendor's registrable domain from "Sam <sam@mail.apex.example>"; None for free mail."""
    domain = from_address.rpartition("@")[2].split(">")[0].strip().lower()
    if not DOMAIN.match(domain):
        return None
    key = registrable(domain)
    return None if key in FREE_MAIL else key


async def _known(conn: AsyncConnection, workspace_id: UUID) -> set[str]:
    """Vendor names the person already works with (an RTR or an application), spaces removed,
    to compare with a domain's name part."""
    cur = await conn.execute(
        "SELECT vendor_key FROM rtr_records WHERE workspace_id = %(ws)s UNION"
        " SELECT c.name FROM applications a JOIN jobs j ON j.id = a.job_id"
        " JOIN companies c ON c.id = j.company_id WHERE a.workspace_id = %(ws)s",
        {"ws": workspace_id},
    )
    return {norm_company(name).replace(" ", "") for (name,) in await cur.fetchall()}


async def for_mails(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, rows: list[dict[str, Any]]
) -> dict[UUID, MailScreenerOut]:
    keys = {r["id"]: mail_key(r["from_address"]) for r in rows}
    cur = await conn.execute(
        "SELECT vendor_key, answer, muted_until, ask_again_at FROM vendor_screens"
        " WHERE workspace_id = %s AND user_id = %s AND vendor_key = ANY(%s)",
        (workspace_id, user_id, [k for k in keys.values() if k]),
    )
    given = {k: (a, m, again) for k, a, m, again in await cur.fetchall()}
    known = await _known(conn, workspace_id) if any(keys.values()) else set()
    now = datetime.now(UTC)
    out: dict[UUID, MailScreenerOut] = {}
    for r in rows:
        key = keys[r["id"]]
        answer, muted, again = given.get(key or "", (None, None, None))
        ask = (
            key is not None
            and r["direction"] == "received"
            and not r["sender_flags"]
            and key.split(".")[0] not in known
            and (answer is None or (answer == "later" and again is not None and again <= now))
        )
        out[r["id"]] = MailScreenerOut(vendor_key=key, ask=ask, answer=answer, muted_until=muted)
    return out


async def muted_count(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> int:
    cur = await conn.execute(
        f"SELECT count(*) FROM mail_messages WHERE workspace_id = %s AND user_id = %s"  # noqa: S608
        f" AND {MUTED_MAIL}",
        (workspace_id, user_id),
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def answer(
    pool: AsyncConnectionPool, who: Principal, vendor_key: str, said: str
) -> VendorScreenOut:
    now = datetime.now(UTC)
    muted = now + timedelta(days=MUTE_DAYS) if said == "no" else None
    again = now + timedelta(days=LATER_DAYS) if said == "later" else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "INSERT INTO vendor_screens (workspace_id, user_id, vendor_key, answer, answered_at,"
            " muted_until, ask_again_at) VALUES (%s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id, vendor_key)"
            " DO UPDATE SET answer = excluded.answer,"
            " answered_at = excluded.answered_at, muted_until = excluded.muted_until,"
            " ask_again_at = excluded.ask_again_at"
            " RETURNING vendor_key, answer, answered_at, muted_until, ask_again_at",
            (who.workspace_id, who.user_id, vendor_key, said, now, muted, again),
        )
        row = await cur.fetchone()
    if row is None:  # an upsert always returns its row
        raise RuntimeError("vendor screen not stored")
    return VendorScreenOut(
        vendor_key=row[0],
        answer=row[1],
        answered_at=row[2],
        muted_until=row[3],
        ask_again_at=row[4],
    )


async def export(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    """The person's own answers, for "Download everything"."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT vendor_key, answer, answered_at, muted_until, ask_again_at FROM vendor_screens"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY vendor_key",
            (who.workspace_id, who.user_id),
        )
        names = ("vendor_key", "answer", "answered_at", "muted_until", "ask_again_at")
        return [dict(zip(names, row, strict=True)) for row in await cur.fetchall()]

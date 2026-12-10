from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import anyio
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.schemas import SAME_OPENING_CAP
from careeros_api.mail import repo as mail_repo
from careeros_api.openingorigin.origin import VendorCopy, likely_first
from careeros_api.openingorigin.schemas import OpeningOriginOut, OpeningOriginTerm
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

# One row per vendor mail of these jobs, earliest first. Rows are the person's own (person_only
# policy since 0118), so every kept body opens with their key.
_COPIES = """
SELECT s.job_id, s.sender_name, s.arrived_at, coalesce(f.facts, '{}'::jsonb) AS facts,
  m.id AS mail_id, m.body_enc
FROM mail_job_sources s
JOIN jobs o ON o.id = s.job_id AND o.owner_workspace_id = %(ws)s
LEFT JOIN job_facts f ON f.job_id = s.job_id
LEFT JOIN mail_messages m ON m.workspace_id = s.workspace_id AND m.provider_id = s.provider_id
  AND m.user_id = s.user_id
WHERE s.job_id = ANY(%(ids)s) AND s.workspace_id = %(ws)s AND s.user_id = %(user)s
  AND s.kind = 'vendor_requirement'
ORDER BY s.arrived_at, s.job_id
LIMIT %(limit)s
"""
_TERMS: dict[str, OpeningOriginTerm] = {
    "w2": "w2",
    "w2_only": "w2",
    "c2c": "c2c",
    "corp_to_corp_ok": "c2c",
    "1099": "1099",
}


async def likely_first_copy(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, job_id: UUID
) -> OpeningOriginOut:
    scope = mail_repo.Scope(who.workspace_id, who.user_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT 1 FROM jobs WHERE id = %s AND (owner_workspace_id IS NULL"
            " OR owner_workspace_id = %s)",
            (job_id, who.workspace_id),
        )
        if await cur.fetchone() is None:
            raise NotFoundError
        others = await jobs_repo.same_opening(conn, who.workspace_id, job_id, SAME_OPENING_CAP)
        # A "likely" copy (same title, client and length only) may be another opening: left out.
        ids = [job_id, *(r["id"] for r in others if r["match"] == "req")]
        limit = SAME_OPENING_CAP + 1
        async with conn.cursor(row_factory=dict_row) as rows:
            await rows.execute(
                _COPIES, {"ids": ids, "ws": who.workspace_id, "user": who.user_id, "limit": limit}
            )
            found = await rows.fetchall()
        dek = (
            await crypto.data_key(conn, kek, who.user_id)
            if any(r["body_enc"] for r in found)
            else b""
        )
    # Opening the bodies and comparing them is CPU work: off the event loop.
    return await anyio.to_thread.run_sync(_guess, dek, scope, found)


def _guess(dek: bytes, scope: mail_repo.Scope, found: list[dict[str, Any]]) -> OpeningOriginOut:
    return likely_first([_copy(r, _open(dek, scope, r)) for r in found])


def _open(dek: bytes, scope: mail_repo.Scope, row: dict[str, Any]) -> str | None:
    if not row["body_enc"]:
        return None
    try:
        return mail_repo.unseal(
            dek, row["body_enc"], scope, "mail_messages", "body_enc", row["mail_id"]
        )
    except crypto.UnreadableError:
        return None


def _copy(row: dict[str, Any], text: str | None) -> VendorCopy:
    facts: dict[str, Any] = row["facts"]
    pay = (facts.get("pay") or {}).get("value")
    rate = currency = None
    if isinstance(pay, dict) and pay.get("period") == "hour":
        try:
            rate = Decimal(str(pay.get("max") or pay.get("min") or 0)) or None
        except InvalidOperation:
            rate = None
        currency = pay.get("currency")
    stated = (facts.get("tax_terms") or {}).get("value")
    terms = {_TERMS[t] for t in (stated if isinstance(stated, list) else [stated]) if t in _TERMS}
    return VendorCopy(
        job_id=row["job_id"],
        vendor=row["sender_name"],
        arrived_at=row["arrived_at"],
        text=text,
        rate=rate if rate and rate > 0 else None,
        currency=currency if isinstance(currency, str) else None,
        term=terms.pop() if len(terms) == 1 else None,
    )

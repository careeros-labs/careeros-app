from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api import sponsors
from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.quality import FREE_MAIL
from careeros_api.jobs.requisitions import norm_company
from careeros_api.jobs.service import stored_quality_flags
from careeros_api.jobtrust.schemas import TrustScoreOut
from careeros_api.jobtrust.score import Facts, Mail, score
from careeros_api.mailrules import registrable
from careeros_api.network import repo as vendors
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

# The person's own job mail behind this job; mail_job_sources and mail_messages are row-secured.
_MAILS = """
SELECT s.sender_email, s.arrived_at, coalesce(m.sender_flags, '{}') AS flags
FROM mail_job_sources s
LEFT JOIN mail_messages m ON m.workspace_id = s.workspace_id AND m.provider_id = s.provider_id
  AND m.user_id = s.user_id
WHERE s.job_id = %s AND s.workspace_id = %s AND s.user_id = %s
ORDER BY s.arrived_at DESC LIMIT 20
"""
# The sender domains of OTHER jobs' mail that the person later gave an RTR for: the only proof
# that a domain belongs to a vendor they have worked with. The vendor's name is never matched.
_PAST_MAIL = """
SELECT DISTINCT r.vendor_key,
  lower(substring(s.sender_email FROM '@([A-Za-z0-9.-]+)[^@]*$')) AS domain
FROM rtr_records r JOIN mail_job_sources s ON s.job_id = r.job_id
WHERE r.workspace_id = %s AND s.workspace_id = %s AND s.user_id = %s
  AND s.sender_email IS NOT NULL AND s.job_id <> %s
LIMIT 1000
"""


async def job_trust(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> TrustScoreOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await jobs_repo.get_job(conn, job_id)
        if row is None:
            raise NotFoundError
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(_MAILS, (job_id, who.workspace_id, who.user_id))
            mails: list[dict[str, Any]] = await cur.fetchall()
        history = await _vendor_history(conn, who, job_id, mails)
        sponsor = await sponsors.history(conn, row["company_name"])
    stored = (row["facts"] or {}).get("quality_flags")
    newest = sponsor["years"][0] if sponsor else None
    return score(
        Facts(
            posting_levels=None
            if stored is None
            else [f.level for f in stored_quality_flags(stored)],
            mails=[Mail(m["arrived_at"], tuple(m["flags"])) for m in mails],
            vendor=history,
            h1b_filings=newest["filings"] if newest else None,
            h1b_source=_h1b_source(sponsor) if sponsor else None,
        )
    )


def _h1b_source(sponsor: dict[str, Any]) -> str:
    return (
        f"{sponsor['source']}, FY{sponsor['years'][0]['fiscal_year']},"
        f" as of {sponsor['as_of']:%-d %b %Y}"
    )


async def _vendor_history(
    conn: AsyncConnection, who: Principal, job_id: UUID, mails: list[dict[str, Any]]
) -> tuple[int, int, str] | None:
    """Your RTRs and answers with the vendor whose earlier mail came from the same registrable
    domain as this job's mail, and that domain. A look-alike on another ending never matches."""
    # shortcut: registrable() knows a short list of two-part endings; see mailrules.senders.
    now = {d for m in mails if (d := _domain(m["sender_email"]))}
    if not now:
        return None
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_PAST_MAIL, (who.workspace_id, who.workspace_id, who.user_id, job_id))
        past = await cur.fetchall()
    seen = [(p["vendor_key"], _domain(f"x@{p['domain']}")) for p in past]
    keys = {k for k, d in seen if d in now}
    matched = {d for _, d in seen if d in now and d}
    if not keys or not matched:
        return None
    rtrs = answers = 0
    for vendor in await vendors.select(conn, who.workspace_id):
        if norm_company(vendor["name"]) in keys:
            rtrs, answers = rtrs + vendor["rtrs"], answers + vendor["replies"]
    return rtrs, answers, min(matched)


def _domain(address: str | None) -> str | None:
    domain = (address or "").rpartition("@")[2].lower().strip(".")
    return registrable(domain) if "." in domain and domain not in FREE_MAIL else None

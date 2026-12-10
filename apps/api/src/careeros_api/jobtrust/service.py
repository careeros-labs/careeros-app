from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api import sponsors
from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.requisitions import norm_company
from careeros_api.jobs.service import stored_quality_flags
from careeros_api.jobtrust.schemas import TrustScoreOut
from careeros_api.jobtrust.score import Facts, Mail, score
from careeros_api.network import repo as vendors
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.trust.repo import own_domain

# The person's own job mail behind this job; mail_job_sources and mail_messages are row-secured.
_MAILS = """
SELECT s.sender_email, s.arrived_at, coalesce(m.sender_flags, '{}') AS flags
FROM mail_job_sources s
LEFT JOIN mail_messages m ON m.workspace_id = s.workspace_id AND m.provider_id = s.provider_id
  AND m.user_id = s.user_id
WHERE s.job_id = %s AND s.workspace_id = %s AND s.user_id = %s
ORDER BY s.arrived_at DESC LIMIT 20
"""


async def job_trust(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> TrustScoreOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await jobs_repo.get_job(conn, job_id)
        if row is None:
            raise NotFoundError
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(_MAILS, (job_id, who.workspace_id, who.user_id))
            mails: list[dict[str, Any]] = await cur.fetchall()
        rtrs = answers = 0
        # A sender's display name may be a person; the email domain says the company.
        domains = {str(m["sender_email"] or "").rpartition("@")[2].lower() for m in mails} - {""}
        for vendor in await vendors.select(conn, who.workspace_id) if domains else []:
            if any(own_domain(d, norm_company(vendor["name"])) for d in domains):
                rtrs, answers = rtrs + vendor["rtrs"], answers + vendor["replies"]
        sponsor = await sponsors.history(conn, row["company_name"])
    stored = (row["facts"] or {}).get("quality_flags")
    newest = sponsor["years"][0] if sponsor else None
    return score(
        Facts(
            posting_levels=None
            if stored is None
            else [f.level for f in stored_quality_flags(stored)],
            mails=[Mail(m["arrived_at"], tuple(m["flags"])) for m in mails],
            vendor=(rtrs, answers) if mails else None,
            h1b_filings=newest["filings"] if newest else None,
            h1b_source=_h1b_source(sponsor) if sponsor else None,
        )
    )


def _h1b_source(sponsor: dict[str, Any]) -> str:
    return (
        f"{sponsor['source']}, FY{sponsor['years'][0]['fiscal_year']},"
        f" as of {sponsor['as_of']:%-d %b %Y}"
    )

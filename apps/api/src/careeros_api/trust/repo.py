"""SQL for a vendor's trust facts. Runs as careeros_app; every query names the workspace, and
mail_messages' row security keeps it to the person's own mail."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection

from careeros_api.jobs.quality import FREE_MAIL
from careeros_api.mailrules import registrable
from careeros_api.network import repo as vendors

# Both queries take the domain after the last "@", up to the first character a domain cannot
# hold, so "Name <a@b.example>" still gives b.example; '' when there is none.
_MAIL_DOMAINS = (
    "SELECT coalesce(lower(substring(from_address FROM '@([A-Za-z0-9.-]+)[^@]*$')), '') AS d,"
    " count(*), count(*) FILTER (WHERE sender_flags <> '{}')"
    " FROM mail_messages WHERE workspace_id = %s GROUP BY d ORDER BY d"
)
# Jobs with a scam-shield sign: those sent by mail (with the sender's domain), and those the
# person gave this vendor an RTR for.
_SCAM_JOBS = (
    "SELECT coalesce(lower(substring(s.sender_email FROM '@([A-Za-z0-9.-]+)[^@]*$')), ''),"
    " false, s.job_id"
    " FROM mail_job_sources s JOIN job_facts f ON f.job_id = s.job_id"
    " WHERE s.workspace_id = %(ws)s AND s.sender_email IS NOT NULL"
    " AND f.facts -> 'quality_flags' @> %(high)s::jsonb"
    " UNION ALL SELECT '', true, r.job_id"
    " FROM rtr_records r JOIN job_facts f ON f.job_id = r.job_id"
    " WHERE r.workspace_id = %(ws)s AND r.vendor_key = %(key)s"
    " AND f.facts -> 'quality_flags' @> %(high)s::jsonb"
)


def own_domain(domain: str, vendor_key: str) -> str | None:
    """The domain's registrable part when its name is the vendor's name: "Apex Systems" owns
    mail.apexsystems.example and apex-systems.example."""
    # shortcut: names only; a vendor whose domain differs from its name ("Infosys BPM" at
    # infosys.example) is not matched until the person can set a vendor's domain.
    if "." not in domain or not vendor_key:
        return None
    company = registrable(domain)
    name = company.split(".")[0].replace("-", "")
    return company if company not in FREE_MAIL and name == vendor_key.replace(" ", "") else None


def main_domain(mails: dict[str, int]) -> str | None:
    """The domain with the most mails; on a tie the first by name, so the answer never depends on
    the order the rows came in."""
    return min(mails, key=lambda d: (-mails[d], d), default=None)


async def facts(conn: AsyncConnection, workspace_id: UUID, vendor_key: str) -> dict[str, Any]:
    found = await vendors.select(conn, workspace_id, vendor_key=vendor_key, limit=1)
    history = found[0] if found else {"rtrs": 0, "submissions": 0, "replies": 0}
    mails: dict[str, int] = {}
    flagged = 0
    cur = await conn.execute(_MAIL_DOMAINS, (workspace_id,))
    for domain, count, warned in await cur.fetchall():
        if own := own_domain(domain, vendor_key):
            mails[own] = mails.get(own, 0) + count
            flagged += warned
    cur = await conn.execute(
        _SCAM_JOBS, {"ws": workspace_id, "key": vendor_key, "high": '[{"level": "high"}]'}
    )
    scam = {
        job
        for domain, by_rtr, job in await cur.fetchall()
        if by_rtr or own_domain(domain, vendor_key)
    }
    domain = main_domain(mails)
    said = None
    if domain:
        cur = await conn.execute(
            "SELECT answered_at::date FROM vendor_screens"
            " WHERE workspace_id = %s AND vendor_key = %s AND answer = 'yes'",
            (workspace_id, domain),
        )
        found_yes = await cur.fetchone()
        said = found_yes[0] if found_yes else None
    return {
        "said_yes": said,
        "rtrs": history["rtrs"],
        "submissions": history["submissions"],
        "replies": history["replies"],
        "scam_posts": len(scam),
        "flagged_mails": flagged,
        "domain": domain,
    }

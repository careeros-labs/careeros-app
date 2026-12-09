"""SQL for apply at the source: read-only, public jobs only. Runs as careeros_app."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row

MAX_CANDIDATES = 100  # postings read for a possible match; reaching it means "unsure"

# Open public postings read from a company's own job board, never the job itself.
_EMPLOYER_COPIES = """
SELECT j.id, j.title, j.url, j.apply_url, j.requisition_id, j.proof_keys,
  c.name AS company_name, coalesce(f.facts, '{}'::jsonb) AS facts
FROM jobs j JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id
WHERE j.owner_workspace_id IS NULL AND j.status = 'active' AND j.id <> %(me)s
  AND j.board_id IS NOT NULL
"""


async def same_opening(
    conn: AsyncConnection,
    me: UUID,
    requisition_id: UUID | None,
    keys: list[str],
) -> list[dict[str, Any]]:
    """Postings in my requisition, or sharing one of my proof keys; oldest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _EMPLOYER_COPIES
            + " AND (j.requisition_id = %(req)s OR j.proof_keys && %(keys)s::text[])"
            " ORDER BY j.first_seen_at, j.id LIMIT 20",
            {"me": me, "req": requisition_id, "keys": keys},
        )
        return await cur.fetchall()


async def at_company(
    conn: AsyncConnection, me: UUID, company: str, title: str
) -> list[dict[str, Any]]:
    """Postings with these title words (jobs/requisitions.norm_title, done here in SQL) at
    companies whose name contains `company` (already normalised); at most MAX_CANDIDATES."""
    like = "%" + company.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _EMPLOYER_COPIES + " AND c.name ILIKE %(like)s"
            " AND btrim(regexp_replace(lower(j.title), '[^a-z0-9+#]+', ' ', 'g')) = %(title)s"
            " ORDER BY j.first_seen_at, j.id LIMIT %(cap)s",
            {"me": me, "like": like, "title": title, "cap": MAX_CANDIDATES},
        )
        return await cur.fetchall()

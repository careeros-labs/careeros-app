"""SQL for Today. Runs as careeros_app inside the user's workspace; read-only."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def waiting(
    conn: AsyncConnection, workspace_id: UUID, stages: tuple[str, ...], days: int, limit: int
) -> list[dict[str, Any]]:
    """Applications (not archived) of open jobs in one of these stages, unchanged for at least
    `days`, oldest change first. Each row carries `total`: how many match before the limit."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT a.id, a.job_id, a.stage, a.stage_changed_at, j.title AS job_title,"
            # A captured job has no shared company; it shows the name its page gave.
            " coalesce(c.name, f.facts->'company_as_given'->>'value') AS company_name,"
            " count(*) OVER () AS total"
            " FROM applications a JOIN jobs j ON j.id = a.job_id"
            " LEFT JOIN companies c ON c.id = j.company_id"
            " LEFT JOIN job_facts f ON f.job_id = j.id"
            " WHERE a.workspace_id = %s AND a.stage = ANY(%s) AND j.status = 'active'"
            " AND a.archived_at IS NULL"
            " AND a.stage_changed_at <= now() - make_interval(days => %s)"
            " ORDER BY a.stage_changed_at, a.id LIMIT %s",
            (workspace_id, list(stages), days, limit),
        )
        return await cur.fetchall()

"""The action log (book architecture/data.md `action_events`): what a person did with jobs, kept
so fit can learn from it later. Rows are only added, inside the transaction of the action itself,
for the person and workspace that transaction is scoped to; they are never changed and go only
with the account.

shortcut: one plain table, no monthly partitions and no 25-month clean-up yet; add both before
the table reaches millions of rows.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

ActionType = Literal[
    "job.save",
    "job.pass",
    "app.applied",
    "app.reply",
    "interview.scheduled",
    "autopilot.undo_skip",
    "autopilot.kill_switch_trip",
]

# A search reloaded all day must not fill the log: impressions stop for the day after this many.
IMPRESSIONS_PER_DAY = 2000

# The job comes from the application when only the application is known.
_ADD = """
INSERT INTO action_events (workspace_id, user_id, type, job_id, application_id, data)
SELECT app_workspace_id(), app_user_id(), %(type)s,
       coalesce(%(job)s::uuid, (SELECT job_id FROM applications WHERE id = %(app)s::uuid)),
       %(app)s::uuid, %(data)s
"""


async def record(
    conn: AsyncConnection,
    type_: ActionType,
    *,
    job_id: UUID | None = None,
    application_id: UUID | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        _ADD, {"type": type_, "job": job_id, "app": application_id, "data": Jsonb(data or {})}
    )


async def job_opened(conn: AsyncConnection, job_id: UUID) -> None:
    """A second open of the same job within 30 minutes (a refetch, another tab) is not logged."""
    await conn.execute(
        "INSERT INTO action_events (workspace_id, user_id, type, job_id)"
        " SELECT app_workspace_id(), app_user_id(), 'job.open', %(job)s"
        " WHERE NOT EXISTS (SELECT 1 FROM action_events WHERE type = 'job.open'"
        "  AND workspace_id = app_workspace_id() AND user_id = app_user_id()"
        "  AND job_id = %(job)s AND occurred_at > now() - interval '30 minutes')",
        {"job": job_id},
    )


async def different_shown(
    conn: AsyncConnection, job_id: UUID, position: int, since: datetime
) -> None:
    """The 'something different' job shown at `position`; not logged again after `since` (the
    start of the person's day) for the same job."""
    await conn.execute(
        "INSERT INTO action_events (workspace_id, user_id, type, job_id, data)"
        " SELECT app_workspace_id(), app_user_id(), 'job.impression', %(job)s,"
        "  jsonb_build_object('list', 'today_different', 'position', %(position)s::int)"
        " WHERE NOT EXISTS (SELECT 1 FROM action_events WHERE type = 'job.impression'"
        "  AND workspace_id = app_workspace_id() AND user_id = app_user_id()"
        "  AND job_id = %(job)s AND data->>'list' = 'today_different'"
        "  AND occurred_at >= %(since)s)",
        {"job": job_id, "position": position, "since": since},
    )


async def jobs_shown(
    conn: AsyncConnection, list_name: str, job_ids: list[UUID], before: int = 0
) -> None:
    """One row per shown job with its place in the list (1 = top; before = rows on earlier pages),
    all in one insert, until the person's cap for the last 24 hours is reached (the batch that
    reaches it is kept whole)."""
    await conn.execute(
        "INSERT INTO action_events (workspace_id, user_id, type, job_id, data)"
        " SELECT app_workspace_id(), app_user_id(), 'job.impression', shown.job,"
        "  jsonb_build_object('list', %s::text, 'position', shown.n + %s)"
        " FROM unnest(%s::uuid[]) WITH ORDINALITY AS shown(job, n)"
        " WHERE (SELECT count(*) FROM action_events WHERE type = 'job.impression'"
        "  AND workspace_id = app_workspace_id() AND user_id = app_user_id()"
        "  AND occurred_at > now() - interval '1 day') < %s",
        (list_name, before, job_ids, IMPRESSIONS_PER_DAY),
    )


async def export_activity(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT occurred_at, actor, type, job_id, application_id, data FROM action_events"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY occurred_at, id",
            (who.workspace_id, who.user_id),
        )
        return await cur.fetchall()

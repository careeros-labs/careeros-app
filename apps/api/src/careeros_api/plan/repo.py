"""SQL for the plan: one row per person. Runs as careeros_app inside the user's workspace."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


async def get(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT applications_target, messages_target, day, day_minutes, day_tasks,"
            " findable_done_at, findable_snoozed_until FROM plans"
            " WHERE workspace_id = %s AND user_id = %s",
            (workspace_id, user_id),
        )
        return await cur.fetchone()


async def save(conn: AsyncConnection, values: dict[str, Any]) -> None:
    """values: workspace_id, user_id, applications_target, messages_target, day, day_minutes,
    day_tasks (a list)."""
    await conn.execute(
        "INSERT INTO plans (workspace_id, user_id, applications_target, messages_target, day,"
        " day_minutes, day_tasks) VALUES (%(workspace_id)s, %(user_id)s,"
        " %(applications_target)s, %(messages_target)s, %(day)s, %(day_minutes)s, %(day_tasks)s)"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET"
        " applications_target = excluded.applications_target,"
        " messages_target = excluded.messages_target, day = excluded.day,"
        " day_minutes = excluded.day_minutes, day_tasks = excluded.day_tasks, updated_at = now()",
        values | {"day_tasks": Jsonb(values["day_tasks"])},
    )


async def set_findable(conn: AsyncConnection, values: dict[str, Any]) -> None:
    """values: workspace_id, user_id, done_at (null keeps the last one), snoozed_until."""
    await conn.execute(
        "INSERT INTO plans (workspace_id, user_id, findable_done_at, findable_snoozed_until)"
        " VALUES (%(workspace_id)s, %(user_id)s, %(done_at)s, %(snoozed_until)s)"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET"
        " findable_done_at = coalesce(excluded.findable_done_at, plans.findable_done_at),"
        " findable_snoozed_until = excluded.findable_snoozed_until, updated_at = now()",
        values,
    )

"""SQL for skill plans. Runs as careeros_app in the person's workspace; row-level security is
the backstop behind the user_id filter."""

from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def rows(conn: AsyncConnection) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT skill, plan, updated_at FROM skill_plans"
            " WHERE user_id = app_user_id() ORDER BY skill"
        )
        return await cur.fetchall()


async def upsert(conn: AsyncConnection, skill: str, plan: str) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO skill_plans (workspace_id, user_id, skill, plan)"
            " VALUES (app_workspace_id(), app_user_id(), %s, %s)"
            " ON CONFLICT (user_id, skill) DO UPDATE SET plan = excluded.plan, updated_at = now()"
            " RETURNING skill, plan, updated_at",
            (skill, plan),
        )
        return await cur.fetchone()


async def delete(conn: AsyncConnection, skill: str) -> None:
    await conn.execute(
        "DELETE FROM skill_plans WHERE user_id = app_user_id() AND skill = %s", (skill,)
    )

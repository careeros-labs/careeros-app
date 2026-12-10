"""SQL for availability windows. Runs as careeros_app inside the user's workspace; every query
also filters on workspace_id and user_id, row-level security is the backstop."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def windows(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT time_zone, weekday, on_date, starts, ends FROM availability_windows"
            " WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY on_date NULLS FIRST, weekday, starts, ends",
            (workspace_id, user_id),
        )
        return await cur.fetchall()


async def replace(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, rows: list[dict[str, Any]]
) -> None:
    # Two saves at once (two tabs) wait in line, so their windows never mix.
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('availability:' || %s, 0))",
        (str(user_id),),
    )
    await conn.execute(
        "DELETE FROM availability_windows WHERE workspace_id = %s AND user_id = %s",
        (workspace_id, user_id),
    )
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO availability_windows"
            " (workspace_id, user_id, time_zone, weekday, on_date, starts, ends)"
            " VALUES (%(workspace_id)s, %(user_id)s, %(time_zone)s, %(weekday)s, %(on_date)s,"
            " %(starts)s, %(ends)s)",
            [{**row, "workspace_id": workspace_id, "user_id": user_id} for row in rows],
        )

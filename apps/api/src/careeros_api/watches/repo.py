"""SQL for watches. Runs as careeros_app; row-level security limits rows to the person."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def list_watches(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, value, created_at FROM watches WHERE workspace_id = %s"
            " ORDER BY created_at, id",
            (workspace_id,),
        )
        return await cur.fetchall()


async def find(
    conn: AsyncConnection, workspace_id: UUID, kind: str, value: str
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, value, created_at FROM watches WHERE workspace_id = %s"
            " AND kind = %s AND lower(value) = lower(%s)",
            (workspace_id, kind, value),
        )
        return await cur.fetchone()


async def insert(conn: AsyncConnection, row: dict[str, Any]) -> dict[str, Any] | None:
    """None when the same name is already watched (another request won the race)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO watches (workspace_id, user_id, kind, value)"
            " VALUES (%(workspace_id)s, %(user_id)s, %(kind)s, %(value)s)"
            " ON CONFLICT DO NOTHING RETURNING id, kind, value, created_at",
            row,
        )
        return await cur.fetchone()


async def delete(conn: AsyncConnection, workspace_id: UUID, watch_id: UUID) -> bool:
    cur = await conn.execute(
        "DELETE FROM watches WHERE workspace_id = %s AND id = %s", (workspace_id, watch_id)
    )
    return cur.rowcount == 1

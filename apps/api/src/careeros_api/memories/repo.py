"""SQL for memories. Runs as careeros_app; every query names the person as well as the workspace,
and row-level security is the backstop."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def items(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, text, source, created_at, updated_at FROM memories"
            " WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY created_at DESC, id DESC",
            (workspace_id, user_id),
        )
        return await cur.fetchall()


async def learning(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> bool:
    cur = await conn.execute(
        "SELECT learn_from_edits FROM memory_settings WHERE workspace_id = %s AND user_id = %s",
        (workspace_id, user_id),
    )
    row = await cur.fetchone()
    return True if row is None else row[0]


async def set_learning(conn: AsyncConnection, workspace_id: UUID, user_id: UUID, on: bool) -> None:
    await conn.execute(
        "INSERT INTO memory_settings (workspace_id, user_id, learn_from_edits) VALUES (%s, %s, %s)"
        " ON CONFLICT (workspace_id, user_id)"
        " DO UPDATE SET learn_from_edits = EXCLUDED.learn_from_edits, updated_at = now()",
        (workspace_id, user_id, on),
    )


async def insert(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, text: str, source: str
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO memories (workspace_id, user_id, text, source) VALUES (%s, %s, %s, %s)"
        " RETURNING id",
        (workspace_id, user_id, text, source),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("memory insert returned nothing")
    made: UUID = row[0]
    return made


async def update(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, memory_id: UUID, text: str
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "UPDATE memories SET text = %s, updated_at = now()"
            " WHERE workspace_id = %s AND user_id = %s AND id = %s"
            " RETURNING id, text, source, created_at, updated_at",
            (text, workspace_id, user_id, memory_id),
        )
        return await cur.fetchone()


async def delete(conn: AsyncConnection, workspace_id: UUID, user_id: UUID, memory_id: UUID) -> bool:
    cur = await conn.execute(
        "DELETE FROM memories WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (workspace_id, user_id, memory_id),
    )
    return cur.rowcount == 1

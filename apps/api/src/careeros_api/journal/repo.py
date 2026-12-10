"""SQL for the journal. Runs as careeros_app; every query names the person as well as the
workspace, and row-level security is the backstop."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_RETURNING = sql.SQL("RETURNING id, text_enc, created_at, updated_at")
_PAGE = sql.SQL(
    "SELECT id, text_enc, created_at, updated_at FROM journal_entries"
    " WHERE workspace_id = %s AND user_id = %s {after}"
    " ORDER BY created_at DESC, id DESC LIMIT %s"
)


async def insert(
    conn: AsyncConnection, entry_id: UUID, workspace_id: UUID, user_id: UUID, sealed: bytes
) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "INSERT INTO journal_entries (id, workspace_id, user_id, text_enc)"
                " VALUES (%s, %s, %s, %s) {}"
            ).format(_RETURNING),
            (entry_id, workspace_id, user_id, sealed),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("journal insert returned nothing")
    return row


async def page(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[dict[str, Any]]:
    since = sql.SQL("AND (created_at, id) < (%s, %s)" if after else "")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_PAGE.format(after=since), (workspace_id, user_id, *(after or ()), limit))
        return await cur.fetchall()


async def update(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, entry_id: UUID, sealed: bytes
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "UPDATE journal_entries SET text_enc = %s, updated_at = now()"
                " WHERE workspace_id = %s AND user_id = %s AND id = %s {}"
            ).format(_RETURNING),
            (sealed, workspace_id, user_id, entry_id),
        )
        return await cur.fetchone()


async def delete(conn: AsyncConnection, workspace_id: UUID, user_id: UUID, entry_id: UUID) -> bool:
    cur = await conn.execute(
        "DELETE FROM journal_entries WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (workspace_id, user_id, entry_id),
    )
    return cur.rowcount == 1

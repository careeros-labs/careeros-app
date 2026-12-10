"""SQL for saved searches. Runs as careeros_app; every query names the workspace."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_COLUMNS = sql.SQL("id, name, filters, frequency, notify, fast_lane, created_at")


async def lock_workspace_alerts(conn: AsyncConnection, workspace_id: UUID) -> None:
    """Two requests at once must not both pass the 20-alert check."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('saved_searches:' || %s::text, 0))",
        (workspace_id,),
    )


async def count_alerts(conn: AsyncConnection, workspace_id: UUID, besides: UUID | None) -> int:
    cur = await conn.execute(
        "SELECT count(*) FROM saved_searches WHERE workspace_id = %s AND notify"
        " AND id IS DISTINCT FROM %s",
        (workspace_id, besides),
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def insert(conn: AsyncConnection, row: dict[str, Any]) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "INSERT INTO saved_searches (workspace_id, user_id, name, filters, frequency,"
                " notify, fast_lane) VALUES (%(workspace_id)s, %(user_id)s, %(name)s,"
                " %(filters)s, %(frequency)s, %(notify)s, %(fast_lane)s) RETURNING {}"
            ).format(_COLUMNS),
            row | {"filters": Jsonb(row["filters"])},
        )
        saved = await cur.fetchone()
    if saved is None:
        raise RuntimeError("saved search insert returned no row")
    return saved


async def get(conn: AsyncConnection, workspace_id: UUID, search_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} FROM saved_searches WHERE workspace_id = %s AND id = %s").format(
                _COLUMNS
            ),
            (workspace_id, search_id),
        )
        return await cur.fetchone()


async def list_all(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {} FROM saved_searches WHERE workspace_id = %s ORDER BY created_at, id"
            ).format(_COLUMNS),
            (workspace_id,),
        )
        return await cur.fetchall()


async def update(
    conn: AsyncConnection, workspace_id: UUID, search_id: UUID, values: dict[str, Any]
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "UPDATE saved_searches SET name = %(name)s, filters = %(filters)s,"
                " frequency = %(frequency)s, notify = %(notify)s, fast_lane = %(fast_lane)s"
                " WHERE workspace_id = %(ws)s AND id = %(id)s RETURNING {}"
            ).format(_COLUMNS),
            values | {"filters": Jsonb(values["filters"]), "ws": workspace_id, "id": search_id},
        )
        return await cur.fetchone()


async def delete(conn: AsyncConnection, workspace_id: UUID, search_id: UUID) -> bool:
    cur = await conn.execute(
        "DELETE FROM saved_searches WHERE workspace_id = %s AND id = %s", (workspace_id, search_id)
    )
    return cur.rowcount == 1


async def due_alerts(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, name, filters, fast_lane, last_sent_at,"
            " coalesce(last_sent_at, created_at) AS since"
            " FROM saved_searches WHERE workspace_id = %s AND user_id = %s AND notify"
            " AND saved_search_due(frequency, last_sent_at) ORDER BY created_at, id",
            (workspace_id, user_id),
        )
        return await cur.fetchall()


async def mark_sent(conn: AsyncConnection, workspace_id: UUID, search_ids: list[UUID]) -> None:
    await conn.execute(
        "UPDATE saved_searches SET last_sent_at = now() WHERE workspace_id = %s AND id = ANY(%s)",
        (workspace_id, search_ids),
    )


async def restore_sent(
    conn: AsyncConnection, workspace_id: UUID, previous: list[tuple[UUID, datetime | None]]
) -> None:
    await conn.execute(
        "UPDATE saved_searches s SET last_sent_at = p.last_sent_at"
        " FROM unnest(%s::uuid[], %s::timestamptz[]) AS p(id, last_sent_at)"
        " WHERE s.workspace_id = %s AND s.id = p.id",
        ([i for i, _ in previous], [t for _, t in previous], workspace_id),
    )


async def add_unsubscribe_token(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, token_hash: bytes
) -> None:
    await conn.execute(
        "INSERT INTO unsubscribe_tokens (token_hash, workspace_id, user_id) VALUES (%s, %s, %s)",
        (token_hash, workspace_id, user_id),
    )


async def unsubscribe_owner(conn: AsyncConnection, token_hash: bytes) -> tuple[UUID, UUID] | None:
    """(workspace_id, user_id) for a live token; runs as careeros_notify, needs no sign-in."""
    cur = await conn.execute(
        "SELECT workspace_id, user_id FROM unsubscribe_owner(%s)", (token_hash,)
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def pause_alerts(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> None:
    await conn.execute(
        "UPDATE saved_searches SET notify = false, fast_lane = false"
        " WHERE workspace_id = %s AND user_id = %s AND notify",
        (workspace_id, user_id),
    )


async def digests_due(conn: AsyncConnection) -> list[tuple[UUID, UUID]]:
    """(workspace_id, user_id) pairs with a due alert, across workspaces (careeros_notify)."""
    cur = await conn.execute("SELECT workspace_id, user_id FROM digests_due()")
    return [(row[0], row[1]) for row in await cur.fetchall()]

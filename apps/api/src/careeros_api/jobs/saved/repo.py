"""SQL for saved searches. Runs as careeros_app; every query names the workspace."""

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

"""SQL for calls and promises. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
"""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_CALLS = sql.SQL(
    "SELECT id, user_id, contact_id, called_at, rtr_given, private_enc, created_at, version"
    " FROM calls WHERE workspace_id = %s"
)
_PROMISES = sql.SQL(
    "SELECT id, user_id, call_id, who_owes, due_on, done_at, private_enc, created_at, version"
    " FROM promises WHERE workspace_id = %s"
)


async def insert_call(conn: AsyncConnection, values: dict[str, Any]) -> bool:
    """False when its Idempotency-Key was used before; nothing is added then."""
    cur = await conn.execute(
        "INSERT INTO calls (id, workspace_id, user_id, contact_id, called_at, rtr_given,"
        " private_enc, idempotency_key) VALUES (%(id)s, %(workspace_id)s, %(user_id)s,"
        " %(contact_id)s, %(called_at)s, %(rtr_given)s, %(private_enc)s, %(idempotency_key)s)"
        " ON CONFLICT (workspace_id, user_id, idempotency_key) WHERE idempotency_key IS NOT NULL"
        " DO NOTHING RETURNING id",
        values,
    )
    return await cur.fetchone() is not None


async def get_call(
    conn: AsyncConnection, workspace_id: UUID, call_id: UUID
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql.SQL("{} AND id = %s").format(_CALLS), (workspace_id, call_id))
        return await cur.fetchone()


async def call_by_key(
    conn: AsyncConnection, workspace_id: UUID, key: UUID
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND idempotency_key = %s").format(_CALLS), (workspace_id, key)
        )
        return await cur.fetchone()


async def open_promises(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID
) -> list[dict[str, Any]]:
    """Every promise not done yet from any call with this contact, oldest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "{} AND done_at IS NULL AND call_id IN"
                " (SELECT id FROM calls WHERE workspace_id = %s AND contact_id = %s)"
                " ORDER BY created_at, id"
            ).format(_PROMISES),
            (workspace_id, workspace_id, contact_id),
        )
        return await cur.fetchall()


async def insert_links(
    conn: AsyncConnection, workspace_id: UUID, owner: UUID, call_id: UUID, ids: list[UUID]
) -> None:
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO call_applications (workspace_id, user_id, call_id, application_id)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(workspace_id, owner, call_id, app_id) for app_id in ids],
        )


async def insert_promises(conn: AsyncConnection, rows: list[dict[str, Any]]) -> None:
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO promises (id, workspace_id, user_id, call_id, who_owes, due_on,"
            " private_enc) VALUES (%(id)s, %(workspace_id)s, %(user_id)s, %(call_id)s,"
            " %(who_owes)s, %(due_on)s, %(private_enc)s)",
            rows,
        )


async def calls_of(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID | None, limit: int
) -> list[dict[str, Any]]:
    """Newest call first; contact_id None = every call of the workspace."""
    where = sql.SQL(" AND contact_id = %s" if contact_id else "")
    args = (workspace_id, contact_id, limit) if contact_id else (workspace_id, limit)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{}{} ORDER BY called_at DESC, id DESC LIMIT %s").format(_CALLS, where), args
        )
        return await cur.fetchall()


async def links(
    conn: AsyncConnection, workspace_id: UUID, call_ids: list[UUID]
) -> list[tuple[UUID, UUID]]:
    cur = await conn.execute(
        "SELECT call_id, application_id FROM call_applications"
        " WHERE workspace_id = %s AND call_id = ANY(%s) ORDER BY application_id",
        (workspace_id, call_ids),
    )
    return [(row[0], row[1]) for row in await cur.fetchall()]


async def promises_of(
    conn: AsyncConnection, workspace_id: UUID, call_ids: list[UUID]
) -> list[dict[str, Any]]:
    """Oldest first, the order they were said in."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND call_id = ANY(%s) ORDER BY created_at, id").format(_PROMISES),
            (workspace_id, call_ids),
        )
        return await cur.fetchall()


async def get_promise(
    conn: AsyncConnection, workspace_id: UUID, promise_id: UUID
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql.SQL("{} AND id = %s").format(_PROMISES), (workspace_id, promise_id))
        return await cur.fetchone()


async def set_done(
    conn: AsyncConnection, workspace_id: UUID, promise_id: UUID, version: int, done: bool
) -> str:
    """Returns "changed", "stale" (version is old) or "missing"."""
    cur = await conn.execute(
        "UPDATE promises SET done_at = CASE WHEN %s THEN coalesce(done_at, now()) END,"
        " version = version + 1 WHERE workspace_id = %s AND id = %s AND version = %s",
        (done, workspace_id, promise_id, version),
    )
    if cur.rowcount == 1:
        return "changed"
    return "stale" if await get_promise(conn, workspace_id, promise_id) else "missing"


async def delete_call(
    conn: AsyncConnection, workspace_id: UUID, call_id: UUID, version: int
) -> str:
    """Returns "deleted", "stale" (version is old) or "missing"."""
    cur = await conn.execute(
        "DELETE FROM calls WHERE workspace_id = %s AND id = %s AND version = %s",
        (workspace_id, call_id, version),
    )
    if cur.rowcount == 1:
        return "deleted"
    found = await conn.execute(
        "SELECT 1 FROM calls WHERE workspace_id = %s AND id = %s", (workspace_id, call_id)
    )
    return "stale" if await found.fetchone() else "missing"

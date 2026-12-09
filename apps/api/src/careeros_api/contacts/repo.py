"""SQL for contacts. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_SELECT = sql.SQL(
    "SELECT id, user_id, role, source, last_contacted_on, private_enc, created_at, updated_at,"
    " version FROM contacts WHERE workspace_id = %s"
)


async def lock_workspace_import(conn: AsyncConnection, workspace_id: UUID) -> None:
    """Two imports at once (a double click, two tabs) must not both add the same people."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('contacts:import:' || %s::text, 0))",
        (workspace_id,),
    )


async def insert(conn: AsyncConnection, values: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO contacts (id, workspace_id, user_id, role, source, last_contacted_on,"
        " private_enc) VALUES (%(id)s, %(workspace_id)s, %(user_id)s, %(role)s, %(source)s,"
        " %(last_contacted_on)s, %(private_enc)s)",
        values,
    )


async def get(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID, *, for_update: bool = False
) -> dict[str, Any] | None:
    lock = sql.SQL(" FOR UPDATE" if for_update else "")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND id = %s{}").format(_SELECT, lock), (workspace_id, contact_id)
        )
        return await cur.fetchone()


async def list_page(
    conn: AsyncConnection, workspace_id: UUID, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    """Newest first. Names are sealed, so the database cannot sort by them."""
    where = sql.SQL(" AND (created_at, id) < (%s, %s)" if after else "")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{}{} ORDER BY created_at DESC, id DESC LIMIT %s").format(_SELECT, where),
            (workspace_id, *(after or ()), limit),
        )
        return await cur.fetchall()


async def update(conn: AsyncConnection, workspace_id: UUID, values: dict[str, Any]) -> None:
    await conn.execute(
        "UPDATE contacts SET role = %(role)s, last_contacted_on = %(last_contacted_on)s,"
        " private_enc = %(private_enc)s, version = version + 1, updated_at = now()"
        " WHERE workspace_id = %(workspace_id)s AND id = %(id)s",
        {**values, "workspace_id": workspace_id},
    )


async def delete(conn: AsyncConnection, workspace_id: UUID, contact_id: UUID, version: int) -> str:
    """Returns "deleted", "stale" (version is old) or "missing"."""
    cur = await conn.execute(
        "DELETE FROM contacts WHERE workspace_id = %s AND id = %s AND version = %s",
        (workspace_id, contact_id, version),
    )
    if cur.rowcount == 1:
        return "deleted"
    return "stale" if await get(conn, workspace_id, contact_id) else "missing"


async def links(
    conn: AsyncConnection, workspace_id: UUID, contact_ids: list[UUID]
) -> list[tuple[UUID, UUID]]:
    """(contact id, application id) pairs, oldest link first."""
    cur = await conn.execute(
        "SELECT contact_id, application_id FROM contact_applications"
        " WHERE workspace_id = %s AND contact_id = ANY(%s) ORDER BY created_at, application_id",
        (workspace_id, contact_ids),
    )
    return [(row[0], row[1]) for row in await cur.fetchall()]


async def replace_links(
    conn: AsyncConnection,
    workspace_id: UUID,
    owner: UUID,
    contact_id: UUID,
    application_ids: list[UUID],
) -> None:
    await conn.execute(
        "DELETE FROM contact_applications WHERE workspace_id = %s AND contact_id = %s"
        " AND NOT (application_id = ANY(%s))",
        (workspace_id, contact_id, application_ids),
    )
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO contact_applications (workspace_id, user_id, contact_id, application_id)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            [(workspace_id, owner, contact_id, app_id) for app_id in application_ids],
        )

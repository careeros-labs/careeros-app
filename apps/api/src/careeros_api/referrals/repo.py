"""SQL for referral asks. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
"""

from datetime import date
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_SELECT = sql.SQL(
    "SELECT id, user_id, contact_id, application_id, asked_on, status, thank_you_on, thanked_at,"
    " private_enc, created_at, updated_at, version FROM referral_asks WHERE workspace_id = %s"
)
# Waiting for an answer, or a thank-you still to send.
_OPEN = sql.SQL(
    " AND (status IN ('asked', 'agreed') OR (thank_you_on IS NOT NULL AND thanked_at IS NULL))"
)


async def insert(conn: AsyncConnection, values: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO referral_asks (id, workspace_id, user_id, contact_id, application_id,"
        " asked_on, status, thank_you_on, private_enc) VALUES (%(id)s, %(workspace_id)s,"
        " %(user_id)s, %(contact_id)s, %(application_id)s, %(asked_on)s, %(status)s,"
        " %(thank_you_on)s, %(private_enc)s)",
        values,
    )


async def get(
    conn: AsyncConnection, workspace_id: UUID, referral_id: UUID, *, for_update: bool = False
) -> dict[str, Any] | None:
    lock = sql.SQL(" FOR UPDATE" if for_update else "")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND id = %s{}").format(_SELECT, lock), (workspace_id, referral_id)
        )
        return await cur.fetchone()


async def listed(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID | None, open_only: bool, limit: int
) -> list[dict[str, Any]]:
    """Newest ask first."""
    where = sql.SQL(" AND contact_id = %s" if contact_id else "")
    args = (workspace_id, contact_id, limit) if contact_id else (workspace_id, limit)
    query = sql.SQL("{}{}{} ORDER BY asked_on DESC, created_at DESC, id DESC LIMIT %s").format(
        _SELECT, where, _OPEN if open_only else sql.SQL("")
    )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, args)
        return await cur.fetchall()


async def newest_ask_between(
    conn: AsyncConnection, workspace_id: UUID, contact_id: UUID, since: date, until: date
) -> date | None:
    cur = await conn.execute(
        "SELECT max(asked_on) FROM referral_asks WHERE workspace_id = %s AND contact_id = %s"
        " AND asked_on BETWEEN %s AND %s",
        (workspace_id, contact_id, since, until),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def update(conn: AsyncConnection, workspace_id: UUID, values: dict[str, Any]) -> None:
    await conn.execute(
        "UPDATE referral_asks SET status = %(status)s, thank_you_on = %(thank_you_on)s,"
        " thanked_at = %(thanked_at)s, private_enc = %(private_enc)s, version = version + 1,"
        " updated_at = now() WHERE workspace_id = %(workspace_id)s AND id = %(id)s",
        {**values, "workspace_id": workspace_id},
    )

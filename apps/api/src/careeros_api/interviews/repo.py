"""SQL for interview rounds. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
Rounds are per person: each is sealed with its owner's key, which only the owner may read, so every
read and change filters on user_id too, also in a workspace two people share.
"""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_SELECT = sql.SQL(
    "SELECT id, user_id, application_id, round_type, format, starts_at, ends_at, other_tz,"
    " outcome, private_enc, created_at, updated_at, version FROM interview_rounds"
    " WHERE workspace_id = %s AND user_id = %s"
)
# shortcut: a round without an end counts as one hour long; ask for ends_at if that misleads.
# Coming up leaves out rounds of archived applications: archived means put away.
_UPCOMING = sql.SQL(
    "{} AND coalesce(ends_at, starts_at + interval '1 hour') > now()"
    " AND application_id IN (SELECT id FROM applications WHERE archived_at IS NULL)"
    " ORDER BY starts_at, id LIMIT %s"
).format(_SELECT)
_PAST = sql.SQL(
    "{} AND coalesce(ends_at, starts_at + interval '1 hour') <= now()"
    " ORDER BY starts_at DESC, id DESC LIMIT %s"
).format(_SELECT)


async def others_of_owner(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, round_id: UUID
) -> list[dict[str, Any]]:
    """Every other round of this person, newest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND id <> %s ORDER BY starts_at DESC, id DESC").format(_SELECT),
            (workspace_id, user_id, round_id),
        )
        return await cur.fetchall()


async def insert(conn: AsyncConnection, values: dict[str, Any]) -> bool:
    """False when the application already has this type of round at this moment (a double click)."""
    cur = await conn.execute(
        "INSERT INTO interview_rounds (id, workspace_id, user_id, application_id, round_type,"
        " format, starts_at, ends_at, other_tz, outcome, private_enc)"
        " VALUES (%(id)s, %(workspace_id)s, %(user_id)s, %(application_id)s, %(round_type)s,"
        " %(format)s, %(starts_at)s, %(ends_at)s, %(other_tz)s, %(outcome)s, %(private_enc)s)"
        " ON CONFLICT (application_id, round_type, starts_at) DO NOTHING RETURNING id",
        values,
    )
    return await cur.fetchone() is not None


async def find_same(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, values: dict[str, Any]
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND application_id = %s AND round_type = %s AND starts_at = %s").format(
                _SELECT
            ),
            (
                workspace_id,
                user_id,
                values["application_id"],
                values["round_type"],
                values["starts_at"],
            ),
        )
        return await cur.fetchone()


async def get(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    round_id: UUID,
    *,
    for_update: bool = False,
) -> dict[str, Any] | None:
    lock = sql.SQL(" FOR UPDATE" if for_update else "")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND id = %s{}").format(_SELECT, lock),
            (workspace_id, user_id, round_id),
        )
        return await cur.fetchone()


async def for_application(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("{} AND application_id = %s ORDER BY starts_at, id").format(_SELECT),
            (workspace_id, user_id, application_id),
        )
        return await cur.fetchall()


async def by_time(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, upcoming: bool, limit: int
) -> list[dict[str, Any]]:
    """Not ended yet, soonest first; or ended, latest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_UPCOMING if upcoming else _PAST, (workspace_id, user_id, limit))
        return await cur.fetchall()


async def update(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, values: dict[str, Any]
) -> None:
    await conn.execute(
        "UPDATE interview_rounds SET round_type = %(round_type)s, format = %(format)s,"
        " starts_at = %(starts_at)s, ends_at = %(ends_at)s, other_tz = %(other_tz)s,"
        " outcome = %(outcome)s, private_enc = %(private_enc)s, version = version + 1,"
        " updated_at = now()"
        " WHERE workspace_id = %(workspace_id)s AND user_id = %(user_id)s AND id = %(id)s",
        {**values, "workspace_id": workspace_id, "user_id": user_id},
    )


async def delete(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, round_id: UUID, version: int
) -> str:
    """Returns "deleted", "stale" (version is old) or "missing"."""
    cur = await conn.execute(
        "DELETE FROM interview_rounds"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s AND version = %s",
        (workspace_id, user_id, round_id, version),
    )
    if cur.rowcount == 1:
        return "deleted"
    return "stale" if await get(conn, workspace_id, user_id, round_id) else "missing"


# A round without an end counts as one hour here too. Touching rounds (one ends at 11:00, the
# next starts at 11:00) do not clash.
_CLASHES = (
    "SELECT a.id AS round_id, b.id, b.application_id, b.round_type, b.starts_at, b.ends_at"
    " FROM interview_rounds a JOIN interview_rounds b"
    " ON b.workspace_id = a.workspace_id AND b.user_id = a.user_id AND b.id <> a.id"
    " AND b.starts_at < coalesce(a.ends_at, a.starts_at + interval '1 hour')"
    " AND a.starts_at < coalesce(b.ends_at, b.starts_at + interval '1 hour')"
    " WHERE a.workspace_id = %s AND a.id = ANY(%s) ORDER BY b.starts_at, b.id"
)


async def clashes(
    conn: AsyncConnection, workspace_id: UUID, round_ids: list[UUID]
) -> list[dict[str, Any]]:
    """For each given round: the other rounds of the same person whose times overlap it."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_CLASHES, (workspace_id, round_ids))
        return await cur.fetchall()


# Rounds that do not overlap but leave under 30 minutes between them (no time to move from one
# call to the next). Touching rounds count here; exactly 30 minutes apart is fine.
_TOO_CLOSE = (
    "SELECT a.id AS round_id, b.id, b.application_id, b.round_type, b.starts_at, b.ends_at"
    " FROM interview_rounds a JOIN interview_rounds b"
    " ON b.workspace_id = a.workspace_id AND b.user_id = a.user_id AND b.id <> a.id"
    " AND b.starts_at"
    " < coalesce(a.ends_at, a.starts_at + interval '1 hour') + interval '30 minutes'"
    " AND a.starts_at"
    " < coalesce(b.ends_at, b.starts_at + interval '1 hour') + interval '30 minutes'"
    " AND NOT (b.starts_at < coalesce(a.ends_at, a.starts_at + interval '1 hour')"
    " AND a.starts_at < coalesce(b.ends_at, b.starts_at + interval '1 hour'))"
    " WHERE a.workspace_id = %s AND a.id = ANY(%s) ORDER BY b.starts_at, b.id"
)


async def too_close(
    conn: AsyncConnection, workspace_id: UUID, round_ids: list[UUID]
) -> list[dict[str, Any]]:
    """For each given round: the person's other rounds less than 30 minutes before or after it."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_TOO_CLOSE, (workspace_id, round_ids))
        return await cur.fetchall()

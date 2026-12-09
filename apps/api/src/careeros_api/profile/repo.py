"""SQL for profiles, profile facts and resumes. Runs as careeros_app; every query names the
workspace.
"""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


async def list_profiles(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, name, is_default, created_at FROM profiles WHERE workspace_id = %s"
            " ORDER BY created_at",
            (workspace_id,),
        )
        return await cur.fetchall()


async def create_profile(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, name: str
) -> dict[str, Any]:
    """The workspace's first profile becomes its default."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO profiles (workspace_id, user_id, name, is_default)"
            " VALUES (%s, %s, %s, NOT EXISTS (SELECT 1 FROM profiles WHERE workspace_id = %s))"
            " RETURNING id, name, is_default, created_at",
            (workspace_id, user_id, name, workspace_id),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("profile insert returned no row")
    return row


async def default_profile_id(conn: AsyncConnection, workspace_id: UUID) -> UUID | None:
    cur = await conn.execute(
        "SELECT id FROM profiles WHERE workspace_id = %s AND is_default", (workspace_id,)
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def rename_profile(
    conn: AsyncConnection, workspace_id: UUID, profile_id: UUID, name: str
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "UPDATE profiles SET name = %s WHERE workspace_id = %s AND id = %s"
            " RETURNING id, name, is_default, created_at",
            (name, workspace_id, profile_id),
        )
        return await cur.fetchone()


async def profile_exists(conn: AsyncConnection, workspace_id: UUID, profile_id: UUID) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM profiles WHERE workspace_id = %s AND id = %s", (workspace_id, profile_id)
    )
    return await cur.fetchone() is not None


async def current_facts(
    conn: AsyncConnection, workspace_id: UUID, profile_id: UUID, prefix: str
) -> dict[str, tuple[UUID, int, Any]]:
    """key → (fact id, version, value) for the newest version of each key under the prefix."""
    cur = await conn.execute(
        "SELECT DISTINCT ON (key) key, id, version, value FROM profile_facts"
        " WHERE workspace_id = %s AND profile_id = %s AND key LIKE %s"
        " ORDER BY key, version DESC",
        (workspace_id, profile_id, prefix.replace("_", "\\_") + "%"),
    )
    return {row[0]: (row[1], row[2], row[3]) for row in await cur.fetchall()}


async def add_fact_version(
    conn: AsyncConnection,
    owner: tuple[UUID, UUID, UUID],
    key: str,
    value: Any,
    previous: tuple[UUID, int] | None,
) -> None:
    """owner = (workspace, profile, user). A typed value is the user's own: it starts confirmed."""
    workspace_id, profile_id, user_id = owner
    prev_id, version = previous if previous else (None, 0)
    await conn.execute(
        "INSERT INTO profile_facts (workspace_id, profile_id, key, value, source, confirmed_at,"
        " version, prev_id, changed_by) VALUES (%s, %s, %s, %s, 'user', now(), %s, %s, %s)",
        (workspace_id, profile_id, key, Jsonb(value), version + 1, prev_id, user_id),
    )


async def find_resume(
    conn: AsyncConnection, workspace_id: UUID, sha256: bytes
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, filename, content_type, size_bytes, line_count, created_at FROM resumes"
            " WHERE workspace_id = %s AND sha256 = %s",
            (workspace_id, sha256),
        )
        return await cur.fetchone()


async def add_resume(conn: AsyncConnection, row: dict[str, Any]) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO resumes (workspace_id, user_id, filename, content_type, size_bytes,"
            " sha256, body, text, line_count) VALUES (%(workspace_id)s, %(user_id)s, %(filename)s,"
            " %(content_type)s, %(size_bytes)s, %(sha256)s, %(body)s, %(text)s, %(line_count)s)"
            " RETURNING id, filename, content_type, size_bytes, line_count, created_at",
            row,
        )
        saved = await cur.fetchone()
    if saved is None:
        raise RuntimeError("resume insert returned no row")
    return saved


async def list_resumes(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, filename, content_type, size_bytes, line_count, created_at FROM resumes"
            " WHERE workspace_id = %s ORDER BY created_at DESC",
            (workspace_id,),
        )
        return await cur.fetchall()


async def resume_text(conn: AsyncConnection, workspace_id: UUID, resume_id: UUID) -> str | None:
    cur = await conn.execute(
        "SELECT text FROM resumes WHERE workspace_id = %s AND id = %s", (workspace_id, resume_id)
    )
    row = await cur.fetchone()
    return row[0] if row else None

"""SQL for profiles, profile facts and resumes. Runs as careeros_app; every query names the
workspace.
"""

from datetime import datetime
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


async def default_profile(conn: AsyncConnection, workspace_id: UUID) -> tuple[UUID, UUID] | None:
    """(profile id, owner user id) of the workspace's default profile."""
    cur = await conn.execute(
        "SELECT id, user_id FROM profiles WHERE workspace_id = %s AND is_default", (workspace_id,)
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def lock_profile(conn: AsyncConnection, workspace_id: UUID, profile_id: UUID) -> None:
    """Holds the profile row until the transaction ends, so its facts change one writer at a
    time."""
    await conn.execute(
        "SELECT 1 FROM profiles WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, profile_id),
    )


async def make_default(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, profile_id: UUID
) -> dict[str, Any] | None:
    """This person's one default becomes this profile; None when it is not one of theirs.
    Their profiles are locked first, so two clicks at once wait in turn (no unique-index error),
    and the two updates run in one transaction, so the one-default index never sees two."""
    cur = await conn.execute(
        "SELECT id FROM profiles WHERE workspace_id = %s AND user_id = %s FOR UPDATE",
        (workspace_id, user_id),
    )
    if profile_id not in {row[0] for row in await cur.fetchall()}:
        return None
    await conn.execute(
        "UPDATE profiles SET is_default = false"
        " WHERE workspace_id = %s AND user_id = %s AND is_default AND id <> %s",
        (workspace_id, user_id, profile_id),
    )
    async with conn.cursor(row_factory=dict_row) as rows:
        await rows.execute(
            "UPDATE profiles SET is_default = true WHERE workspace_id = %s AND user_id = %s"
            " AND id = %s RETURNING id, name, is_default, created_at",
            (workspace_id, user_id, profile_id),
        )
        return await rows.fetchone()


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


async def profile_owner(conn: AsyncConnection, workspace_id: UUID, profile_id: UUID) -> UUID | None:
    """The person the profile belongs to (whose key seals its facts), or None if not found."""
    cur = await conn.execute(
        "SELECT user_id FROM profiles WHERE workspace_id = %s AND id = %s",
        (workspace_id, profile_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def current_facts(
    conn: AsyncConnection, workspace_id: UUID, profile_id: UUID, prefix: str
) -> dict[str, tuple[UUID, int, Any, bytes | None, datetime]]:
    """key → (fact id, version, value, sealed value, saved at), newest version of each key."""
    cur = await conn.execute(
        "SELECT DISTINCT ON (key) key, id, version, value, value_enc, created_at FROM profile_facts"
        " WHERE workspace_id = %s AND profile_id = %s AND key LIKE %s"
        " ORDER BY key, version DESC",
        (workspace_id, profile_id, prefix.replace("_", "\\_") + "%"),
    )
    return {row[0]: (row[1], row[2], row[3], row[4], row[5]) for row in await cur.fetchall()}


async def add_fact_version(
    conn: AsyncConnection,
    owner: tuple[UUID, UUID, UUID],
    fact: tuple[UUID, str, Any, bytes | None],
    previous: tuple[UUID, int] | None,
) -> None:
    """owner = (workspace, profile, user); fact = (id, key, value, sealed value). A typed value is
    the user's own: it starts confirmed."""
    workspace_id, profile_id, user_id = owner
    fact_id, key, value, sealed = fact
    prev_id, version = previous if previous else (None, 0)
    await conn.execute(
        "INSERT INTO profile_facts (id, workspace_id, profile_id, key, value, value_enc, source,"
        " confirmed_at, version, prev_id, changed_by)"
        " VALUES (%s, %s, %s, %s, %s, %s, 'user', now(), %s, %s, %s)",
        (
            fact_id,
            workspace_id,
            profile_id,
            key,
            Jsonb(value),
            sealed,
            version + 1,
            prev_id,
            user_id,
        ),
    )


async def forget(
    conn: AsyncConnection, workspace_id: UUID, profile_id: UUID, keys: tuple[str, str]
) -> int:
    """keys = (sensitive key, its consent key). Deletes every version of both, but only if some
    version holds a value. A restrictive policy lets the app delete these keys and nothing else."""
    value_key, consent_key = keys
    cur = await conn.execute(
        "DELETE FROM profile_facts WHERE workspace_id = %s AND profile_id = %s AND key IN (%s, %s)"
        " AND EXISTS (SELECT 1 FROM profile_facts f WHERE f.workspace_id = %s"
        " AND f.profile_id = %s AND f.key = %s"
        " AND (f.value_enc IS NOT NULL OR f.value <> 'null'::jsonb))",
        (workspace_id, profile_id, value_key, consent_key, workspace_id, profile_id, value_key),
    )
    return cur.rowcount


async def forget_key(conn: AsyncConnection, workspace_id: UUID, profile_id: UUID, key: str) -> int:
    """Deletes every version of one key; the restrictive policy allows only some keys."""
    cur = await conn.execute(
        "DELETE FROM profile_facts WHERE workspace_id = %s AND profile_id = %s AND key = %s",
        (workspace_id, profile_id, key),
    )
    return cur.rowcount


async def plain_facts(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, key: str
) -> list[tuple[UUID, Any]]:
    """(fact id, value) of the person's facts under `key` still stored in plain, locked."""
    cur = await conn.execute(
        "SELECT f.id, f.value FROM profile_facts f JOIN profiles p ON p.id = f.profile_id"
        " WHERE f.workspace_id = %s AND p.user_id = %s AND f.key = %s AND f.value_enc IS NULL"
        " AND f.value <> 'null'::jsonb FOR UPDATE OF f",
        (workspace_id, user_id, key),
    )
    return [(row[0], row[1]) for row in await cur.fetchall()]


async def seal_fact(conn: AsyncConnection, fact_id: UUID, sealed: bytes) -> None:
    await conn.execute(
        "UPDATE profile_facts SET value = 'null'::jsonb, value_enc = %s WHERE id = %s",
        (sealed, fact_id),
    )


async def find_resume(
    conn: AsyncConnection, workspace_id: UUID, mark: bytes, plain_sha256: bytes
) -> dict[str, Any] | None:
    """The same file uploaded before: by its keyed mark, or by plain SHA-256 on a row from before
    encryption that encrypt-existing has not sealed yet."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, filename, content_type, size_bytes, line_count, created_at FROM resumes"
            " WHERE workspace_id = %s AND (sha256 = %s OR (body_enc IS NULL AND sha256 = %s))",
            (workspace_id, mark, plain_sha256),
        )
        return await cur.fetchone()


async def add_resume(conn: AsyncConnection, row: dict[str, Any]) -> dict[str, Any]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO resumes (id, workspace_id, user_id, filename, content_type, size_bytes,"
            " sha256, body_enc, text_enc, line_count) VALUES (%(id)s, %(workspace_id)s,"
            " %(user_id)s, %(filename)s, %(content_type)s, %(size_bytes)s, %(sha256)s,"
            " %(body_enc)s, %(text_enc)s, %(line_count)s)"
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


async def newest_resume(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> dict[str, Any] | None:
    """The person's own newest upload with its file; never a workspace mate's."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, filename, content_type, body, body_enc, text, text_enc FROM resumes"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
            (workspace_id, user_id),
        )
        return await cur.fetchone()


async def newest_resume_id(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> UUID | None:
    """The person's own newest upload, without its file; never a workspace mate's."""
    cur = await conn.execute(
        "SELECT id FROM resumes WHERE workspace_id = %s AND user_id = %s"
        " ORDER BY created_at DESC, id DESC LIMIT 1",
        (workspace_id, user_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


_ENGAGEMENT = (
    "SELECT id, resume_id, line, fields_enc, version, confirmed_at FROM resume_engagements"
)


async def engagements(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, resume_id: UUID | None = None
) -> list[dict[str, Any]]:
    """The person's confirmed entries, of one resume or of all, by resume and line."""
    query = _ENGAGEMENT + " WHERE workspace_id = %s AND user_id = %s"
    params: list[Any] = [workspace_id, user_id]
    if resume_id is not None:
        query += " AND resume_id = %s"
        params.append(resume_id)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query + " ORDER BY resume_id, line", params)
        return await cur.fetchall()


async def engagement_for_update(
    conn: AsyncConnection, resume_id: UUID, line: int
) -> tuple[UUID, int] | None:
    cur = await conn.execute(
        "SELECT id, version FROM resume_engagements WHERE resume_id = %s AND line = %s FOR UPDATE",
        (resume_id, line),
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def save_engagement(
    conn: AsyncConnection, row: dict[str, Any], replace: bool
) -> dict[str, Any] | None:
    """Replaces the row's values (replace) or adds it; None when another request added the same
    entry first."""
    if replace:
        query = (
            "UPDATE resume_engagements SET fields_enc = %(fields_enc)s, version = version + 1,"
            " confirmed_at = now() WHERE id = %(id)s RETURNING version, confirmed_at"
        )
    else:
        query = (
            "INSERT INTO resume_engagements (id, workspace_id, user_id, resume_id, line,"
            " fields_enc) VALUES (%(id)s, %(workspace_id)s, %(user_id)s, %(resume_id)s,"
            " %(line)s, %(fields_enc)s) ON CONFLICT (resume_id, line) DO NOTHING"
            " RETURNING version, confirmed_at"
        )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, row)
        return await cur.fetchone()


async def resume_text(
    conn: AsyncConnection, workspace_id: UUID, resume_id: UUID
) -> tuple[UUID, str | None, bytes | None] | None:
    """(uploader, plain text of a row from before encryption, sealed text)."""
    cur = await conn.execute(
        "SELECT user_id, text, text_enc FROM resumes WHERE workspace_id = %s AND id = %s",
        (workspace_id, resume_id),
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2]) if row else None


async def plain_resumes(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> list[tuple[UUID, bytes, str]]:
    """(id, file, text) of the person's resumes still stored in plain, locked."""
    cur = await conn.execute(
        "SELECT id, body, text FROM resumes WHERE workspace_id = %s AND user_id = %s"
        " AND body_enc IS NULL FOR UPDATE",
        (workspace_id, user_id),
    )
    return [(row[0], row[1], row[2]) for row in await cur.fetchall()]


async def seal_resume(
    conn: AsyncConnection, resume_id: UUID, sealed: tuple[bytes, bytes], mark: bytes
) -> None:
    body_enc, text_enc = sealed
    await conn.execute(
        "UPDATE resumes SET body = NULL, text = NULL, body_enc = %s, text_enc = %s, sha256 = %s"
        " WHERE id = %s",
        (body_enc, text_enc, mark, resume_id),
    )


async def plaintext_owners(conn: AsyncConnection) -> list[tuple[UUID, UUID]]:
    """(workspace, person) pairs that still have rows from before encryption, in any workspace.
    A SECURITY DEFINER function owned by careeros_keys; it returns IDs only."""
    cur = await conn.execute("SELECT workspace_id, user_id FROM plaintext_owners()")
    return [(row[0], row[1]) for row in await cur.fetchall()]

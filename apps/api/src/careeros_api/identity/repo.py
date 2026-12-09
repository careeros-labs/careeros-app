from datetime import timedelta
from uuid import UUID

from psycopg import AsyncConnection


async def issue_magic_link(
    conn: AsyncConnection, token_hash: bytes, email: str, ttl: timedelta, per_hour: int
) -> bool:
    cur = await conn.execute(
        "SELECT magic_link_issue(%s, %s, %s, %s, interval '1 hour')",
        (token_hash, email, ttl, per_hour),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def consume_magic_link(conn: AsyncConnection, token_hash: bytes) -> str | None:
    cur = await conn.execute("SELECT magic_link_consume(%s)", (token_hash,))
    row = await cur.fetchone()
    return row[0] if row else None


async def sign_in(
    conn: AsyncConnection, provider: str, subject: str, email: str
) -> tuple[UUID, UUID]:
    cur = await conn.execute(
        "SELECT user_id, workspace_id FROM identity_sign_in(%s, %s, %s)", (provider, subject, email)
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("identity_sign_in returned no row")
    return row[0], row[1]


async def create_session(
    conn: AsyncConnection,
    session_hash: bytes,
    user_id: UUID,
    workspace_id: UUID,
    lifetimes: tuple[timedelta, timedelta],
    user_agent: str | None,
) -> None:
    idle, absolute = lifetimes
    await conn.execute(
        "INSERT INTO sessions (id, user_id, workspace_id, idle_expires_at, absolute_expires_at,"
        " user_agent) VALUES (%s, %s, %s, now() + %s, now() + %s, %s)",
        (session_hash, user_id, workspace_id, idle, absolute, user_agent),
    )


async def resolve_session(
    conn: AsyncConnection, session_hash: bytes, idle: timedelta
) -> tuple[UUID, UUID] | None:
    cur = await conn.execute(
        "SELECT user_id, workspace_id FROM session_resolve(%s, %s)", (session_hash, idle)
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def revoke_session(conn: AsyncConnection, session_hash: bytes) -> None:
    await conn.execute("UPDATE sessions SET revoked_at = now() WHERE id = %s", (session_hash,))


async def get_user(
    conn: AsyncConnection, user_id: UUID
) -> tuple[UUID, str, str | None, str] | None:
    cur = await conn.execute("SELECT id, email, name, role FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return (row[0], row[1], row[2], row[3]) if row else None

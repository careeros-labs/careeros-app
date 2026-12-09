from datetime import datetime, timedelta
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


async def list_sessions(
    conn: AsyncConnection, user_id: UUID, workspace_id: UUID, current: bytes
) -> list[tuple[str, datetime, datetime, str | None, bool]]:
    """Live sessions as (public id, created, last seen, user agent, is the current one). The public
    id is a hash of the stored hash, so the list never shows what the cookie check compares."""
    cur = await conn.execute(
        "SELECT encode(sha256(id), 'hex'), created_at, last_seen_at, user_agent, id = %s"
        " FROM sessions WHERE user_id = %s AND workspace_id = %s"
        # Live as session_resolve decides it: not revoked, not idle too long, not past its end.
        " AND revoked_at IS NULL AND idle_expires_at > now() AND absolute_expires_at > now()"
        " ORDER BY last_seen_at DESC",
        (current, user_id, workspace_id),
    )
    return [(r[0], r[1], r[2], r[3], r[4]) for r in await cur.fetchall()]


async def end_session(
    conn: AsyncConnection, public_id: str, user_id: UUID, workspace_id: UUID
) -> bytes | None:
    """Returns the ended session's stored hash; None when the person has no such live session."""
    cur = await conn.execute(
        "UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND workspace_id = %s"
        " AND encode(sha256(id), 'hex') = %s AND revoked_at IS NULL"
        " AND idle_expires_at > now() AND absolute_expires_at > now() RETURNING id",
        (user_id, workspace_id, public_id),
    )
    row = await cur.fetchone()
    return bytes(row[0]) if row else None


async def end_all_sessions(conn: AsyncConnection, user_id: UUID) -> None:
    await conn.execute(
        "UPDATE sessions SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
        (user_id,),
    )


async def signed_in_since(conn: AsyncConnection, session_hash: bytes, within: timedelta) -> bool:
    """True when this session's sign-in happened in the last `within`."""
    cur = await conn.execute(
        "SELECT reauth_at > now() - %s FROM sessions WHERE id = %s", (within, session_hash)
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def list_oauth_grants(
    conn: AsyncConnection, max_age: timedelta
) -> list[tuple[UUID, str, list[str], datetime, datetime]]:
    """The scoped person's live extension sign-ins in the scoped workspace."""
    cur = await conn.execute(
        "SELECT id, client_id, scopes, created_at, last_used_at FROM oauth_grants_list(%s)",
        (max_age,),
    )
    return [(r[0], r[1], list(r[2]), r[3], r[4]) for r in await cur.fetchall()]


async def revoke_oauth_grants(conn: AsyncConnection, grant_id: UUID | None) -> int:
    """Ends one of the scoped person's grants, or all of them (None); returns how many."""
    cur = await conn.execute("SELECT oauth_grants_revoke(%s)", (grant_id,))
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def get_user(
    conn: AsyncConnection, user_id: UUID
) -> tuple[UUID, str, str | None, str] | None:
    cur = await conn.execute("SELECT id, email, name, role FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return (row[0], row[1], row[2], row[3]) if row else None


async def has_accepted(conn: AsyncConnection, user_id: UUID, terms: str, privacy: str) -> bool:
    cur = await conn.execute(
        "SELECT count(DISTINCT purpose) = 2 FROM consents"
        " WHERE user_id = %s AND grantee = 'careeros' AND revoked_at IS NULL"
        " AND ((purpose = 'terms' AND notice_version = %s)"
        " OR (purpose = 'privacy' AND notice_version = %s))",
        (user_id, terms, privacy),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def record_acceptance(
    conn: AsyncConnection, user_id: UUID, workspace_id: UUID, terms: str, privacy: str
) -> None:
    """The 18+ answer was given on the sign-up form, so it carries the terms version."""
    rows = [("age_18_or_older", terms), ("terms", terms), ("privacy", privacy)]
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose,"
            " notice_version, channel) VALUES (%s, %s, 'careeros', 'account', %s, %s, 'web')",
            [(workspace_id, user_id, purpose, version) for purpose, version in rows],
        )
    await conn.execute("SELECT user_confirm_age_18()")


async def create_oauth_code(
    conn: AsyncConnection,
    code_hash: bytes,
    who: tuple[UUID, UUID],
    request: tuple[str, str, str, list[str]],
    ttl: timedelta,
) -> None:
    """who = (user, workspace); request = (client_id, redirect_uri, code_challenge, scopes)."""
    user_id, workspace_id = who
    client_id, redirect_uri, challenge, scopes = request
    await conn.execute(
        "INSERT INTO oauth_codes (code_hash, workspace_id, user_id, client_id, redirect_uri,"
        " code_challenge, scopes, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, now() + %s)",
        (code_hash, workspace_id, user_id, client_id, redirect_uri, challenge, scopes, ttl),
    )


async def use_oauth_code(
    conn: AsyncConnection, code_hash: bytes
) -> tuple[str, str, str, list[str]] | None:
    """Spends the code; returns (client_id, redirect_uri, code_challenge, scopes)."""
    cur = await conn.execute(
        "SELECT client_id, redirect_uri, code_challenge, scopes FROM oauth_code_use(%s)",
        (code_hash,),
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2], row[3]) if row else None


async def start_oauth_grant(
    conn: AsyncConnection,
    code_hash: bytes,
    pair: tuple[bytes, bytes],
    ttls: tuple[timedelta, ...],
    jkt: str | None,
) -> bool:
    """jkt = the DPoP key thumbprint the grant is bound to; None = a Bearer grant."""
    cur = await conn.execute(
        "SELECT oauth_grant_start(%s, %s, %s, %s, %s, %s)", (code_hash, *pair, *ttls, jkt)
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def refresh_oauth(
    conn: AsyncConnection,
    old_hash: bytes,
    client_id: str,
    pair: tuple[bytes, bytes],
    ttls: tuple[timedelta, ...],
    jkt: str | None,
    max_age: timedelta,
) -> list[str] | None:
    """jkt = the thumbprint of the proof sent with this refresh; it must equal the grant's. A grant
    older than max_age is refused and ended."""
    cur = await conn.execute(
        "SELECT oauth_refresh(%s, %s, %s, %s, %s, %s, %s, %s)",
        (old_hash, client_id, *pair, *ttls, jkt, max_age),
    )
    row = await cur.fetchone()
    return list(row[0]) if row and row[0] is not None else None


async def resolve_oauth_token(
    conn: AsyncConnection, token_hash: bytes
) -> tuple[UUID, UUID, list[str], str | None] | None:
    """(user, workspace, scopes, jkt); jkt None = a Bearer token."""
    cur = await conn.execute(
        "SELECT user_id, workspace_id, scopes, jkt FROM oauth_token_resolve_jkt(%s)",
        (token_hash,),
    )
    row = await cur.fetchone()
    return (row[0], row[1], list(row[2]), row[3]) if row else None


async def use_dpop_jti(conn: AsyncConnection, jti_hash: bytes, ttl: timedelta) -> bool:
    """False = this proof was used before (a replay)."""
    cur = await conn.execute("SELECT dpop_jti_use(%s, %s)", (jti_hash, ttl))
    row = await cur.fetchone()
    return bool(row and row[0])


async def revoke_oauth(conn: AsyncConnection, token_hash: bytes) -> None:
    await conn.execute("SELECT oauth_revoke(%s)", (token_hash,))

from datetime import datetime, timedelta
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from careeros_api.identity.schemas import MeUpdateIn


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
) -> tuple[UUID, UUID] | None:
    """(user, workspace); None when the account is deleted or already has another identity of
    this provider."""
    cur = await conn.execute(
        "SELECT user_id, workspace_id FROM identity_sign_in(%s, %s, %s)", (provider, subject, email)
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else None


async def account_email(conn: AsyncConnection, provider: str, subject: str) -> str | None:
    """The sign-in address of the account this outside identity is linked to, if any."""
    cur = await conn.execute("SELECT identity_account_email(%s, %s)", (provider, subject))
    row = await cur.fetchone()
    return row[0] if row else None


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


async def locale_of(conn: AsyncConnection, user_id: UUID) -> tuple[str, str]:
    cur = await conn.execute("SELECT locale, currency FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return (row[0], row[1]) if row else ("en-US", "USD")


async def get_user(
    conn: AsyncConnection, user_id: UUID
) -> tuple[UUID, str, str | None, str, str | None] | None:
    cur = await conn.execute(
        "SELECT id, email, name, role, time_zone FROM users WHERE id = %s", (user_id,)
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2], row[3], row[4]) if row else None


async def update_me(conn: AsyncConnection, user_id: UUID, changes: MeUpdateIn) -> None:
    """One UPDATE: a field left out keeps its saved value (a null time zone clears it)."""
    await conn.execute(
        "UPDATE users SET time_zone = CASE WHEN %(zone_sent)s THEN %(zone)s ELSE time_zone END,"
        " locale = coalesce(%(locale)s, locale), currency = coalesce(%(currency)s, currency)"
        " WHERE id = %(id)s",
        {
            "zone_sent": "timezone" in changes.model_fields_set,
            "zone": changes.timezone,
            "locale": changes.locale,
            "currency": changes.currency,
            "id": user_id,
        },
    )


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
) -> tuple[str, str, str, list[str], UUID, UUID] | None:
    """Spends the code; returns (client_id, redirect_uri, code_challenge, scopes, user_id,
    workspace_id)."""
    cur = await conn.execute(
        "SELECT client_id, redirect_uri, code_challenge, scopes, user_id, workspace_id"
        " FROM oauth_code_use(%s)",
        (code_hash,),
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2], row[3], row[4], row[5]) if row else None


async def start_oauth_grant(
    conn: AsyncConnection,
    code_hash: bytes,
    pair: tuple[bytes, bytes],
    ttls: tuple[timedelta, ...],
    jkt: str | None,
) -> UUID | None:
    """The new grant's id, or None. jkt = the DPoP key thumbprint the grant is bound to; None = a
    Bearer grant."""
    cur = await conn.execute(
        "SELECT oauth_grant_start(%s, %s, %s, %s, %s, %s)", (code_hash, *pair, *ttls, jkt)
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def refresh_oauth(
    conn: AsyncConnection,
    old_hash: bytes,
    client_id: str,
    pair: tuple[bytes, bytes],
    ttls: tuple[timedelta, ...],
    jkt: str | None,
) -> list[str] | None:
    """jkt = the thumbprint of the proof sent with this refresh; it must equal the grant's."""
    cur = await conn.execute(
        "SELECT oauth_refresh(%s, %s, %s, %s, %s, %s, %s)",
        (old_hash, client_id, *pair, *ttls, jkt),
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


async def revoke_oauth(conn: AsyncConnection, token_hash: bytes) -> tuple[UUID, UUID, UUID] | None:
    """(grant_id, user_id, workspace_id) of the grant this ended; None = nothing was live."""
    cur = await conn.execute(
        "SELECT grant_id, user_id, workspace_id FROM oauth_revoke_grant(%s)", (token_hash,)
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2]) if row else None


# Opening the jobs list again within 30 minutes of the last open is the same visit, so the "New"
# marks stay while the person moves between the list and a job.
_VISIT = """
UPDATE users SET last_feed_visit_at = now(),
  previous_feed_visit_at = CASE WHEN last_feed_visit_at < now() - interval '30 minutes'
                                THEN last_feed_visit_at ELSE previous_feed_visit_at END
WHERE id = %s
RETURNING previous_feed_visit_at
"""


async def visit_jobs(conn: AsyncConnection, user_id: UUID) -> datetime | None:
    """Marks the jobs list as opened now. Returns when the person last looked before this visit
    (jobs first seen later are new), or None on a first visit."""
    cur = await conn.execute(_VISIT, (user_id,))
    row = await cur.fetchone()
    return row[0] if row else None


async def jobs_visit_since(conn: AsyncConnection, user_id: UUID) -> datetime | None:
    """The time visit_jobs last returned: when the person last looked before this visit."""
    cur = await conn.execute("SELECT previous_feed_visit_at FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return row[0] if row else None


async def onboarding_done(conn: AsyncConnection, user_id: UUID, lock: bool = False) -> list[str]:
    """The saved welcome steps (users.settings -> onboarding -> done). lock: before a change, so two
    saves at once never lose a step."""
    query = "SELECT settings->'onboarding'->'done' FROM users WHERE id = %s"
    cur = await conn.execute(query + (" FOR UPDATE" if lock else ""), (user_id,))
    row = await cur.fetchone()
    done = row[0] if row else None
    return [step for step in done if isinstance(step, str)] if isinstance(done, list) else []


async def set_onboarding_done(conn: AsyncConnection, user_id: UUID, done: list[str]) -> None:
    # || keeps every other settings key (mail_auto_move, ...).
    await conn.execute(
        "UPDATE users SET settings = settings"
        " || jsonb_build_object('onboarding', jsonb_build_object('done', %s::jsonb))"
        " WHERE id = %s",
        (Jsonb(done), user_id),
    )

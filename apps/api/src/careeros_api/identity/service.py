import logging
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote
from uuid import UUID

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import repo
from careeros_api.identity.schemas import ExtensionGrantOut, MeOut, SessionOut, SignedInOut
from careeros_api.identity.tokens import digest, new_secret
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AcceptanceRequiredError,
    LinkExpiredError,
    NotFoundError,
    ReauthRequiredError,
    StaleNoticeError,
    UnauthenticatedError,
)
from careeros_api.platform.mail import Email, Mailer
from careeros_api.settings import Settings

IDLE = timedelta(days=14)
ABSOLUTE = timedelta(days=60)
LINK_TTL = timedelta(minutes=15)
LINKS_PER_HOUR = 3
# Signing out everywhere needs a sign-in this recent.
REAUTH_WINDOW = timedelta(minutes=10)
# Checked in order: Edge and Chrome user agents also name Safari, iPhone ones also name Mac OS X.
_BROWSERS = (
    ("Edg/", "Edge"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
_SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "Mac"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)
# Turned on as each part of the product ships.
FEATURE_FLAGS: dict[str, bool] = {"jobs": True, "tracker": True, "profile": True}

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    workspace_id: UUID
    session_hash: bytes


@dataclass(frozen=True)
class NewSession:
    cookie_value: str
    principal: Principal


async def send_magic_link(
    pool: AsyncConnectionPool, settings: Settings, mailer: Mailer, email: str
) -> None:
    """Sends a link only to invited addresses; callers answer the same either way."""
    if email not in settings.allowed_email_set:
        return
    token = new_secret()
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        issued = await repo.issue_magic_link(conn, digest(token), email, LINK_TTL, LINKS_PER_HOUR)
    if not issued:
        return
    link = f"{settings.public_url}/sign-in/link#token={quote(token)}"
    email_out = Email(to=email, subject="Your CareerOS sign-in link", body=_link_text(link))
    try:
        # smtplib blocks; run it off the event loop so one slow mail server stalls nobody else.
        await anyio.to_thread.run_sync(mailer.send, email_out)
    except OSError as exc:
        # Answer the same as for anyone else, so a mail outage never shows who is invited.
        logger.warning("mail.send_failed", extra={"error": type(exc).__name__})


async def sign_in_with_link(
    pool: AsyncConnectionPool, settings: Settings, token: str, user_agent: str | None
) -> NewSession:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        email = await repo.consume_magic_link(conn, digest(token))
        # Re-check the invite list: someone may have been removed since the link was sent.
        if email is None or email not in settings.allowed_email_set:
            raise LinkExpiredError
        user_id, workspace_id = await repo.sign_in(conn, "email", email, email)
    cookie_value = new_secret()
    principal = Principal(user_id, workspace_id, digest(cookie_value))
    async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
        await repo.create_session(
            conn, principal.session_hash, user_id, workspace_id, (IDLE, ABSOLUTE), user_agent
        )
    return NewSession(cookie_value, principal)


async def principal_from_cookie(pool: AsyncConnectionPool, cookie_value: str | None) -> Principal:
    if not cookie_value:
        raise UnauthenticatedError
    session_hash = digest(cookie_value)
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        found = await repo.resolve_session(conn, session_hash, IDLE)
    if found is None:
        raise UnauthenticatedError
    return Principal(found[0], found[1], session_hash)


async def sign_out(pool: AsyncConnectionPool, principal: Principal) -> None:
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        await repo.revoke_session(conn, principal.session_hash)


async def get_me(pool: AsyncConnectionPool, settings: Settings, principal: Principal) -> MeOut:
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        user = await repo.get_user(conn, principal.user_id)
        accepted = await repo.has_accepted(
            conn, principal.user_id, settings.terms_version, settings.privacy_version
        )
    if user is None:
        raise UnauthenticatedError
    user_id, email, name, role = user
    return MeOut(
        id=user_id,
        email=email,
        name=name,
        role=role,
        workspace_id=principal.workspace_id,
        flags=FEATURE_FLAGS,
        needs_acceptance=not accepted,
    )


async def require_acceptance(
    pool: AsyncConnectionPool, settings: Settings, principal: Principal
) -> Principal:
    """Raises acceptance_required until the person accepts the current terms and privacy notice."""
    async with scoped_tx(pool, user_id=principal.user_id, workspace_id=None) as conn:
        accepted = await repo.has_accepted(
            conn, principal.user_id, settings.terms_version, settings.privacy_version
        )
    if not accepted:
        raise AcceptanceRequiredError
    return principal


async def accept_terms(
    pool: AsyncConnectionPool, settings: Settings, principal: Principal, terms: str, privacy: str
) -> None:
    """Records the 18+ answer and both notices; accepting the same versions again adds rows."""
    if (terms, privacy) != (settings.terms_version, settings.privacy_version):
        raise StaleNoticeError(
            terms_version=settings.terms_version, privacy_version=settings.privacy_version
        )
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        await repo.record_acceptance(
            conn, principal.user_id, principal.workspace_id, terms, privacy
        )


async def signed_in_devices(
    pool: AsyncConnectionPool, settings: Settings, principal: Principal
) -> SignedInOut:
    max_age = timedelta(days=settings.oauth_grant_max_age_days)
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        sessions = await repo.list_sessions(
            conn, principal.user_id, principal.workspace_id, principal.session_hash
        )
        grants = await repo.list_oauth_grants(conn, max_age)
    return SignedInOut(
        sessions=[
            SessionOut(
                id=public_id,
                device=device_label(agent),
                created_at=created,
                last_seen_at=seen,
                current=current,
            )
            for public_id, created, seen, agent, current in sessions
        ],
        extensions=[
            ExtensionGrantOut(
                id=grant_id, client_id=client, scopes=scopes, created_at=created, last_used_at=used
            )
            for grant_id, client, scopes, created, used in grants
        ],
    )


async def end_signed_in(pool: AsyncConnectionPool, principal: Principal, item_id: str) -> bool:
    """Ends one of the person's sessions or extension sign-ins. True = it was this session."""
    try:
        grant_id = UUID(item_id)
    except ValueError:
        grant_id = None
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        if grant_id is not None:
            if await repo.revoke_oauth_grants(conn, grant_id) == 0:
                raise NotFoundError
            return False
        ended = await repo.end_session(conn, item_id, principal.user_id, principal.workspace_id)
    if ended is None:
        raise NotFoundError
    return ended == principal.session_hash


async def sign_out_everywhere(pool: AsyncConnectionPool, principal: Principal) -> None:
    """Ends every session of the person, this one too, and every extension sign-in."""
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        if not await repo.signed_in_since(conn, principal.session_hash, REAUTH_WINDOW):
            raise ReauthRequiredError
        await repo.end_all_sessions(conn, principal.user_id)
        await repo.revoke_oauth_grants(conn, None)


def device_label(user_agent: str | None) -> str:
    """A short name such as "Chrome on Mac", so the list never shows the whole user agent."""
    agent = user_agent or ""
    browser = next((name for key, name in _BROWSERS if key in agent), None)
    system = next((name for key, name in _SYSTEMS if key in agent), None)
    return f"{browser} on {system}" if browser and system else "Unknown device"


def _link_text(link: str) -> str:
    return (
        "Click to sign in to CareerOS. The link works once and expires in 15 minutes.\n\n"
        f"{link}\n\nIf you did not ask for this, you can ignore this email."
    )


async def email_of(conn: AsyncConnection, user_id: UUID) -> str | None:
    """The user's sign-in address, for system mail such as alert digests."""
    user = await repo.get_user(conn, user_id)
    return user[1] if user else None


async def account_of(conn: AsyncConnection, user_id: UUID) -> tuple[str | None, str | None]:
    """(sign-in address, account name), for filling forms."""
    user = await repo.get_user(conn, user_id)
    return (user[1], user[2]) if user else (None, None)

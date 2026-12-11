import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from uuid import UUID

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import repo
from careeros_api.identity.google import GoogleError
from careeros_api.identity.schemas import (
    ONBOARDING_STEPS,
    MeOut,
    MeUpdateIn,
    OnboardingOut,
    OnboardingStep,
)
from careeros_api.identity.tokens import digest, new_secret
from careeros_api.notify.messages import render
from careeros_api.platform import legal_log
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AcceptanceRequiredError,
    LinkExpiredError,
    StaleNoticeError,
    UnauthenticatedError,
)
from careeros_api.platform.mail import Email, Mailer
from careeros_api.settings import Settings

IDLE = timedelta(days=14)
ABSOLUTE = timedelta(days=60)
LINK_TTL = timedelta(minutes=15)
LINKS_PER_HOUR = 3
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
    # The person's zone is not known before they sign in, so the time is shown in UTC.
    text = render(
        "SIGN_IN_LINK",
        link=link,
        minutes=int(LINK_TTL.total_seconds() // 60),
        expires=datetime.now(UTC) + LINK_TTL,
    )
    email_out = Email(to=email, subject=text.subject, body=text.body)
    try:
        # smtplib blocks; run it off the event loop so one slow mail server stalls nobody else.
        await anyio.to_thread.run_sync(mailer.send, email_out)
    except OSError as exc:
        # Answer the same as for anyone else, so a mail outage never shows who is invited.
        logger.warning("mail.send_failed", extra={"error": type(exc).__name__})


async def sign_in_with_link(
    pool: AsyncConnectionPool, settings: Settings, token: str, user_agent: str | None
) -> NewSession:
    try:
        async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
            email = await repo.consume_magic_link(conn, digest(token))
            # Re-check the invite list: someone may have been removed since the link was sent.
            if email is None or email not in settings.allowed_email_set:
                raise LinkExpiredError
            found = await repo.sign_in(conn, "email", email, email)
        if found is None:
            raise LinkExpiredError
    except LinkExpiredError:
        await legal_log.record("auth.failed", "denied")
        raise
    return await _new_session(pool, *found, user_agent)


async def sign_in_with_google(
    pool: AsyncConnectionPool, settings: Settings, subject: str, email: str, user_agent: str | None
) -> NewSession:
    """`email` must be one Google verified. GoogleError not_allowed when the account is not on the
    invite list; account_conflict when the account is deleted or already linked to another Google
    account.

    An account already linked to this Google subject is checked by its own sign-in address, so a
    person whose Google address changed still reaches their account.
    """
    try:
        async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
            linked = await repo.account_email(conn, "google", subject)
            if (linked or email).lower() not in settings.allowed_email_set:
                raise GoogleError("not_allowed")
            found = await repo.sign_in(conn, "google", subject, email)
        if found is None:
            raise GoogleError("account_conflict")
    except GoogleError:
        await legal_log.record("auth.failed", "denied")
        raise
    return await _new_session(pool, *found, user_agent)


async def _new_session(
    pool: AsyncConnectionPool, user_id: UUID, workspace_id: UUID, user_agent: str | None
) -> NewSession:
    cookie_value = new_secret()
    principal = Principal(user_id, workspace_id, digest(cookie_value))
    async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
        await repo.create_session(
            conn, principal.session_hash, user_id, workspace_id, (IDLE, ABSOLUTE), user_agent
        )
    await legal_log.record("auth.sign_in", "ok", actor_id=user_id, workspace_id=workspace_id)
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


async def session_is_live(pool: AsyncConnectionPool, principal: Principal) -> bool:
    """For a long-open stream: false once the session was signed out, revoked or timed out."""
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        return await repo.resolve_session(conn, principal.session_hash, IDLE) is not None


async def sign_out(pool: AsyncConnectionPool, principal: Principal) -> None:
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        await repo.revoke_session(conn, principal.session_hash)
    await legal_log.record(
        "auth.sign_out", "ok", actor_id=principal.user_id, workspace_id=principal.workspace_id
    )


async def get_me(pool: AsyncConnectionPool, settings: Settings, principal: Principal) -> MeOut:
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        return await _me(conn, settings, principal)


async def update_me(
    pool: AsyncConnectionPool, settings: Settings, principal: Principal, changes: MeUpdateIn
) -> MeOut:
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        await repo.update_me(conn, principal.user_id, changes)
        return await _me(conn, settings, principal)


async def onboarding(
    pool: AsyncConnectionPool, principal: Principal, add: list[OnboardingStep] | None = None
) -> OnboardingOut:
    """The done welcome steps; with add, those steps join them (once each, in the steps' order)."""
    async with scoped_tx(
        pool, user_id=principal.user_id, workspace_id=principal.workspace_id
    ) as conn:
        done = set(await repo.onboarding_done(conn, principal.user_id, lock=bool(add)))
        if add:
            done |= set(add)
            await repo.set_onboarding_done(
                conn, principal.user_id, [step for step in ONBOARDING_STEPS if step in done]
            )
    return OnboardingOut(steps_done=[step for step in ONBOARDING_STEPS if step in done])


async def _me(conn: AsyncConnection, settings: Settings, principal: Principal) -> MeOut:
    user = await repo.get_user(conn, principal.user_id)
    if user is None:
        raise UnauthenticatedError
    accepted = await repo.has_accepted(
        conn, principal.user_id, settings.terms_version, settings.privacy_version
    )
    user_id, email, name, role, zone = user
    locale, currency = await repo.locale_of(conn, principal.user_id)
    return MeOut(
        id=user_id,
        email=email,
        name=name,
        role=role,
        workspace_id=principal.workspace_id,
        flags=FEATURE_FLAGS | {"google_sign_in": settings.google_sign_in},
        needs_acceptance=not accepted,
        timezone=zone,
        locale=locale,
        currency=currency,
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
    await legal_log.record(
        "consent.given",
        "ok",
        actor_id=principal.user_id,
        workspace_id=principal.workspace_id,
        object_type="terms",
    )


async def email_of(conn: AsyncConnection, user_id: UUID) -> str | None:
    """The user's sign-in address, for system mail such as alert digests."""
    user = await repo.get_user(conn, user_id)
    return user[1] if user else None


async def account_of(conn: AsyncConnection, user_id: UUID) -> tuple[str | None, str | None]:
    """(sign-in address, account name), for filling forms."""
    user = await repo.get_user(conn, user_id)
    return (user[1], user[2]) if user else (None, None)

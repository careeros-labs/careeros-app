"""Mail accounts: keep a connected mailbox with its refresh token sealed, show it, sync it now,
forget it.

The refresh token is sealed with the person's data key (platform/crypto.py), bound to its row,
and opened only to revoke it. It is never returned, logged or stored in plain text.
"""

import logging
from uuid import UUID, uuid7

import anyio
import httpx2
from psycopg import AsyncConnection, sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal, email_of
from careeros_api.mail import gmail, repo, signals
from careeros_api.mail.schemas import (
    DEFAULT_HOLD_MINUTES,
    KEEP_DAYS,
    MailAccuracyOut,
    MailAutoRepliesOut,
    MailCategoryAccuracy,
    MailCategoryCount,
    MailCountsOut,
    MailOlderOut,
    MailPauseIn,
    MailRunOut,
    MailStatusOut,
)
from careeros_api.mail.signals import WARMUP_REJECTIONS, MailCategory
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    MailNotConnectedError,
    MailPausedError,
    MailScopeMissingError,
    MailSendScopeMissingError,
    NotAllowedError,
)
from careeros_api.settings import Settings

logger = logging.getLogger(__name__)
# What a mailbox keeps when only its grant changes: every column but the identity, the grant and
# the drafts switch (a test reads the table's columns, so a new one must be listed here).
CARRIED = (
    "connected_at",
    "last_sync_at",
    "history_id",
    "sync_requested_at",
    "paused",
    "pending_ids",
    "pending_history_id",
    "last_run",
    "skip_streak",
    "backfill_ids",
    "backfill_total",
    "keep_days",
    "quick_checked_at",
    "quick_check_after",
    "auto_reply_types",
    "auto_reply_hold_minutes",
)
# The longest Google gets to revoke for a deleted account, so it never holds the deletion up.
REVOKE_WAIT = 5.0


async def may_auto_reply(pool: AsyncConnectionPool, settings: Settings, who: Principal) -> bool:
    """The person's sign-in address is on the automatic-replies list (empty list = nobody)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        email = await email_of(conn, who.user_id)
    return email is not None and email.lower() in settings.auto_reply_allowed_set


async def may_connect(pool: AsyncConnectionPool, settings: Settings, who: Principal) -> bool:
    """The person's sign-in address is on the Gmail list (empty list = nobody)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        email = await email_of(conn, who.user_id)
    return email is not None and email.lower() in settings.gmail_allowed_set


async def save(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    address: str,
    scopes: list[str],
    refresh_token: str,
) -> None:
    """Connecting again replaces the old connection and keeps how long mail stays, and drafts to
    Gmail while Google still grants them."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _replace(conn, kek, who, address, scopes, refresh_token)


async def save_with_drafts(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    address: str,
    scopes: list[str],
    refresh_token: str,
) -> bool:
    """Google's answer to turning "Save reply drafts to Gmail" on (see _regrant). Drafts are on
    only when Google really granted gmail.compose; returns whether they are."""
    on = gmail.COMPOSE in scopes
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _regrant(conn, kek, who, address, scopes, refresh_token)
        await conn.execute(
            "UPDATE mail_accounts SET drafts_enabled = %s WHERE workspace_id = %s AND user_id = %s",
            (on, who.workspace_id, who.user_id),
        )
    return on


async def save_with_send(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    address: str,
    scopes: list[str],
    refresh_token: str,
) -> bool:
    """Google's answer to asking for the send permission (automatic replies; see _regrant).
    Returns whether Google really granted gmail.send; the person then turns reply types on."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _regrant(conn, kek, who, address, scopes, refresh_token)
    return gmail.SEND in scopes


async def _regrant(
    conn: AsyncConnection,
    kek: Kek,
    who: Principal,
    address: str,
    scopes: list[str],
    refresh_token: str,
) -> None:
    """The same mailbox gets the new token and scopes in a new row that carries its reading
    state over, so mail reading goes on where it was (the app may not change a stored token), and
    keeps drafts on while Google still grants them; another mailbox replaces it as a reconnect
    does."""
    columns = sql.SQL(", ").join(map(sql.Identifier, CARRIED))
    cur = await conn.execute(
        sql.SQL(
            "DELETE FROM mail_accounts WHERE workspace_id = %s AND user_id = %s"
            " AND address = %s RETURNING drafts_enabled, {}"
        ).format(columns),
        (who.workspace_id, who.user_id, address),
    )
    old = await cur.fetchone()
    if old is None:
        await _replace(conn, kek, who, address, scopes, refresh_token)
        return
    dek = await crypto.data_key(conn, kek, who.user_id)
    row_id = uuid7()
    sealed = crypto.seal(dek, refresh_token.encode(), _ad(who, row_id))
    drafts = old[0] and gmail.COMPOSE in scopes
    await conn.execute(
        sql.SQL(
            "INSERT INTO mail_accounts (id, workspace_id, user_id, provider, address,"
            " scopes, token_enc, drafts_enabled, {}) VALUES (%s, %s, %s, 'google', %s, %s, %s,"
            " %s, {})"
        ).format(columns, sql.SQL(", ").join([sql.Placeholder()] * len(CARRIED))),
        (row_id, who.workspace_id, who.user_id, address, scopes, sealed, drafts, *old[1:]),
    )


async def _replace(
    conn: AsyncConnection,
    kek: Kek,
    who: Principal,
    address: str,
    scopes: list[str],
    refresh_token: str,
) -> None:
    dek = await crypto.data_key(conn, kek, who.user_id)
    row_id = uuid7()
    sealed = crypto.seal(dek, refresh_token.encode(), _ad(who, row_id))
    cur = await conn.execute(
        "DELETE FROM mail_accounts WHERE workspace_id = %s AND user_id = %s"
        " RETURNING keep_days, drafts_enabled",
        (who.workspace_id, who.user_id),
    )
    old = await cur.fetchone()
    await conn.execute(
        "INSERT INTO mail_accounts (id, workspace_id, user_id, provider, address, scopes,"
        " token_enc, keep_days, drafts_enabled) VALUES (%s, %s, %s, 'google', %s, %s, %s, %s, %s)",
        (
            row_id,
            who.workspace_id,
            who.user_id,
            address,
            scopes,
            sealed,
            old[0] if old else None,
            bool(old and old[1]) and gmail.COMPOSE in scopes,
        ),
    )


async def status(pool: AsyncConnectionPool, settings: Settings, who: Principal) -> MailStatusOut:
    can_connect = settings.google_sign_in and await may_connect(pool, settings, who)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT provider, address, scopes, connected_at, last_sync_at, needs_reconnect,"
            " paused, last_run, skip_streak, keep_days, backfill_total, cardinality(backfill_ids),"
            " greatest(quick_checked_at, last_sync_at), drafts_enabled AND %s = ANY(scopes),"
            " %s = ANY(scopes), auto_reply_types, auto_reply_hold_minutes"
            " FROM mail_accounts WHERE workspace_id = %s AND user_id = %s",
            (gmail.COMPOSE, gmail.SEND, who.workspace_id, who.user_id),
        )
        row = await cur.fetchone()
        messages, jobs, unsorted = await repo.counts(conn, _scope(who))
        by_category = await repo.category_counts(conn, _scope(who))
        auto_move = await repo.auto_move(conn, who.user_id)
        to_confirm = max(0, WARMUP_REJECTIONS - await repo.confirmed_rejections(conn, _scope(who)))
    allowed = await may_auto_reply(pool, settings, who)
    counts = MailCountsOut(
        messages=messages,
        jobs=jobs,
        by_category=[
            MailCategoryCount.model_validate({"category": category, "messages": n})
            for category, n in sorted(by_category.items())
        ],
    )
    unknown_share = unsorted / messages if messages else None
    if row is None:
        return MailStatusOut(
            connected=False,
            can_connect=can_connect,
            provider=None,
            address=None,
            scopes=[],
            connected_at=None,
            last_sync_at=None,
            last_checked_at=None,
            needs_reconnect=False,
            paused=False,
            drafts_enabled=False,
            keep_mail="until_deleted",
            window_months=settings.mail_window_months,
            check_every_minutes=settings.mail_sync_minutes,
            older_mail=None,
            auto_move=auto_move,
            rejections_to_confirm=to_confirm,
            rejections_warmup_total=WARMUP_REJECTIONS,
            last_run=None,
            skip_streak=0,
            reading_broken=False,
            counts=counts,
            auto_replies=MailAutoRepliesOut(
                allowed=allowed, send_granted=False, types=[], hold_minutes=DEFAULT_HOLD_MINUTES
            ),
            unknown_share=unknown_share,
            accuracy=accuracy(),
        )
    provider, address, scopes, connected_at, last_sync_at, needs_reconnect, paused, run = row[:8]
    streak, keep_days, total, left, last_checked_at, drafts_enabled = row[8:14]
    send_granted, types, hold_minutes = row[14:]
    return MailStatusOut(
        connected=True,
        can_connect=can_connect,
        provider=provider,
        address=address,
        scopes=scopes,
        connected_at=connected_at,
        last_sync_at=last_sync_at,
        last_checked_at=last_checked_at,
        needs_reconnect=needs_reconnect,
        paused=paused,
        drafts_enabled=drafts_enabled,
        keep_mail=next(k for k, days in KEEP_DAYS.items() if days == keep_days),
        window_months=settings.mail_window_months,
        check_every_minutes=settings.mail_sync_minutes,
        older_mail=MailOlderOut(read=total - left, total=total) if total is not None else None,
        auto_move=auto_move,
        rejections_to_confirm=to_confirm,
        rejections_warmup_total=WARMUP_REJECTIONS,
        last_run=MailRunOut.model_validate(run) if run else None,
        skip_streak=streak,
        reading_broken=streak >= settings.mail_skip_alert_runs,
        counts=counts,
        auto_replies=MailAutoRepliesOut(
            allowed=allowed, send_granted=send_granted, types=types, hold_minutes=hold_minutes
        ),
        unknown_share=unknown_share,
        accuracy=accuracy(),
    )


def accuracy() -> MailAccuracyOut:
    none = {"mails": 0, "caught": 0, "called": 0}  # no blind set yet: nothing was tested
    categories: list[MailCategory] = ["confirmation", "interview", "offer", "rejection"]
    rows = {c: signals.ACCURACY["categories"].get(c, none) for c in categories}
    return MailAccuracyOut(
        mails=signals.ACCURACY["mails"],
        categories=[
            MailCategoryAccuracy(
                category=c,
                mails=rows[c]["mails"],
                caught=rows[c]["caught"],
                wrong=rows[c]["called"] - rows[c]["caught"],
                moves_on_its_own=signals.tested_sure(c),
            )
            for c in categories
        ],
    )


async def request_sync(pool: AsyncConnectionPool, who: Principal, *, older: bool = False) -> None:
    """The scheduler starts the sync within seconds. older: forget the history position, so the
    run lists the whole window again (mail already kept is skipped by its Gmail id). Raises
    MailNotConnectedError, or MailPausedError while reading is paused."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "UPDATE mail_accounts SET sync_requested_at = now(),"
            " history_id = CASE WHEN %(older)s THEN NULL ELSE history_id END"
            " WHERE workspace_id = %(ws)s AND user_id = %(user)s AND NOT needs_reconnect"
            " RETURNING paused",
            {"older": older, "ws": who.workspace_id, "user": who.user_id},
        )
        row = await cur.fetchone()
        if row is None:
            raise MailNotConnectedError
        if row[0]:
            raise MailPausedError  # rolls the request back


async def update(
    pool: AsyncConnectionPool, settings: Settings, who: Principal, change: MailPauseIn
) -> None:
    """Pause or resume, how long kept mail stays, drafts to Gmail on or off, and automatic
    replies. Raises NotAllowedError for automatic replies off the founders list (turning them all
    off is always allowed), MailNotConnectedError without a mailbox, and MailScopeMissingError for
    drafts on before Google granted gmail.compose, or a reply type on before it granted
    gmail.send."""
    turning_on = bool(change.auto_reply_types) or change.auto_reply_hold_minutes is not None
    if turning_on and not await may_auto_reply(pool, settings, who):
        raise NotAllowedError
    keep = change.keep_mail is not None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "UPDATE mail_accounts SET paused = coalesce(%s, paused),"
            " drafts_enabled = coalesce(%s, drafts_enabled),"
            " keep_days = CASE WHEN %s THEN %s::int ELSE keep_days END,"
            " auto_reply_types = coalesce(%s, auto_reply_types),"
            " auto_reply_hold_minutes = coalesce(%s, auto_reply_hold_minutes)"
            " WHERE workspace_id = %s AND user_id = %s"
            " RETURNING %s = ANY(scopes), %s = ANY(scopes)",
            (
                change.paused,
                change.drafts_enabled,
                keep,
                KEEP_DAYS[change.keep_mail] if change.keep_mail else None,
                change.auto_reply_types,
                change.auto_reply_hold_minutes,
                who.workspace_id,
                who.user_id,
                gmail.COMPOSE,
                gmail.SEND,
            ),
        )
        row = await cur.fetchone()
        if row is None:
            raise MailNotConnectedError
        # Each raise rolls the whole change back.
        if change.drafts_enabled and not row[0]:
            raise MailScopeMissingError
        if change.auto_reply_types and not row[1]:
            raise MailSendScopeMissingError


async def set_auto_move(pool: AsyncConnectionPool, who: Principal, on: bool) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "UPDATE users SET settings = settings || jsonb_build_object('mail_auto_move',"
            " %s::boolean) WHERE id = %s",
            (on, who.user_id),
        )


async def disconnect(
    pool: AsyncConnectionPool,
    kek: Kek,
    http: httpx2.AsyncClient,
    who: Principal,
    delete_data: bool = False,
) -> None:
    """Deletes the connection, then asks Google to forget the grant. A failed revoke still leaves
    nothing here; the person can also remove CareerOS in their Google account. delete_data also
    deletes the kept job mail and the jobs that came only from it (not jobs with an application)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if delete_data:
            await repo.delete_data(conn, _scope(who))
        cur = await conn.execute(
            "DELETE FROM mail_accounts WHERE workspace_id = %s AND user_id = %s"
            " RETURNING id, token_enc",
            (who.workspace_id, who.user_id),
        )
        row = await cur.fetchone()
        if row is None:
            return
        token = await _open_token(conn, kek, who, row)
    await _revoke(http, who, token)


async def revoke_grant(
    pool: AsyncConnectionPool, kek: Kek, http: httpx2.AsyncClient, who: Principal
) -> None:
    """Asks Google to forget the grant and leaves the row as it is, for an account being deleted.
    A failure, or no answer within REVOKE_WAIT, is only logged: Google never holds up a
    deletion."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id, token_enc FROM mail_accounts WHERE workspace_id = %s AND user_id = %s",
            (who.workspace_id, who.user_id),
        )
        row = await cur.fetchone()
        if row is None:
            return
        token = await _open_token(conn, kek, who, row)
    with anyio.move_on_after(REVOKE_WAIT) as waited:
        await _revoke(http, who, token)
    if waited.cancelled_caught:
        logger.warning("mail.revoke_failed", extra={"user_id": str(who.user_id)})


async def _open_token(
    conn: AsyncConnection, kek: Kek, who: Principal, row: tuple[UUID, bytes]
) -> str | None:
    try:
        dek = await crypto.data_key(conn, kek, who.user_id)
        return crypto.unseal(dek, row[1], _ad(who, row[0])).decode()
    except crypto.UnreadableError:
        return None


async def _revoke(http: httpx2.AsyncClient, who: Principal, token: str | None) -> None:
    if token is None or not await gmail.revoke(http, token):
        logger.warning("mail.revoke_failed", extra={"user_id": str(who.user_id)})


def _scope(who: Principal) -> repo.Scope:
    return repo.Scope(who.workspace_id, who.user_id)


def _ad(who: Principal, row_id: UUID) -> bytes:
    return crypto.bound_to("mail_accounts", "token_enc", who.workspace_id, who.user_id, row_id)

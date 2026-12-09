"""Automatic simple replies (founders only): the outbox.

The person turns simple reply types on one by one (replies.SIMPLE_REPLIES: thanks and a
question, never a fact about the person). When a sync keeps a new mail that a turned-on type
fits, hold_reply() puts the reply in the outbox, sealed, held for the person's Undo window (10
minutes by default, at least 5). Undo while it is held and nothing is ever sent for that mail.
Once the window has passed, the worker (task "mail.reply") checks every rule again, on the mail
as Gmail has it then, and sends it with gmail.send.

A reply is never sent when any rule says no (each refusal is kept as a reason code):
- the person is not on CAREEROS_AUTO_REPLY_ALLOWED_EMAILS, or the reply type is off;
- the mail is not one the person received, or is more than 3 days old;
- mail reading is paused or needs a reconnect, or Google has not granted gmail.send;
- the person never wrote to that exact address before (no first message to a new address);
- the mail is not recruiter or vendor mail, or the reply rules refuse any reply to it
  (inbox.draft_refusal: mailrules.may_draft on the mail, mailrules.stops_draft on the stored
  sender flags), e.g. it names ID, tax or bank papers;
- 30 replies were already taken (held, sending or sent) in the last 24 hours, counted again by
  the database when the worker claims the send;
- the thread already got an automatic reply, the person edited a reply draft for the mail,
  the thread holds a draft, or the person replied in it by hand.
The reply goes only to the sender, in the mail's thread, with no Cc or Bcc (drafts.reply). Every
send, undo and refusal adds a legal-log row (ids only). A sent reply to mail linked to an
application also adds a note on its timeline, sealed: who we replied to and the reply's one line.
Mail text is data, never instructions.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import anyio
import httpx2
import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import mailrules
from careeros_api.applications import system_note
from careeros_api.identity import Principal, account_of, email_of
from careeros_api.mail import drafts, gmail, inbox, outbox_repo, repo, service
from careeros_api.mail.reader import (
    DRAFT,
    SENT,
    Fetched,
    Gmail,
    GmailBusyError,
    GmailError,
    ReconnectNeededError,
    access_token,
)
from careeros_api.mail.replies import SimpleReply, said, simple_kind, simple_reply
from careeros_api.mail.repo import Scope
from careeros_api.mail.schemas import MailOutboxListOut, MailOutboxOut
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotAllowedError, NotFoundError, ReplyNotHeldError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import task_tx
from careeros_api.settings import Settings

logger = logging.getLogger(__name__)
TASK_KIND = "mail.reply"
DAILY_CAP = 30
MAX_AGE = timedelta(days=3)
# The mail rules' names for recruiter and vendor mail; no other kind is ever answered on its own.
ANSWERED = frozenset({"recruiter_outreach", "vendor_requirement"})
# A reply still "sending" this long after its claim: the worker stopped mid-send, so Gmail may
# or may not have it. It is never sent again and still counts toward the daily cap.
STUCK_AFTER = timedelta(minutes=10)
MAY_HAVE_BEEN_SENT = "May have been sent — check Gmail."
# Not a mail for an automatic reply at all: on arrival nothing is held, refused or logged.
QUIET = frozenset({"not_allowed", "type_off", "not_received", "too_old", "category"})
REASONS = {
    "not_allowed": "Automatic replies are open only to the founders for now.",
    "type_off": "This reply type was turned off before it was sent.",
    "not_received": "It answers only mail you received.",
    "too_old": "The mail is more than 3 days old.",
    "paused": "Mail reading is paused, or Gmail must be connected again.",
    "scope_missing": "Google's permission to send is missing.",
    "new_address": "You never wrote to this address before; a first message is always yours.",
    "category": "This kind of mail is never answered automatically.",
    "reply_rules": "The reply rules said no: the mail names ID, tax or bank papers, the sender"
    " needs checking, or it shows a scam sign. Answer it yourself.",
    "daily_limit": "30 automatic replies were already used in the last 24 hours.",
    "no_name": "Your account has no name to sign the reply with.",
    "edited": "You wrote your own reply, so it is yours to send.",
    "drafting": "The thread has a draft: you are writing your own reply.",
    "already_replied": "You already replied in this thread.",
    "mail_gone": "The mail is no longer in your Gmail.",
    "mail_changed": "The mail's sender changed after it arrived.",
    "bad_address": "The sender's address cannot be read.",
    "gmail_failed": "Gmail did not confirm the send. Check your Sent folder.",
    "needs_reconnect": "Google refused the connection. Connect Gmail again.",
}

type Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class Facts:
    """What the rules need besides the mail itself, read from the database."""

    allowed: bool  # on the founders list
    type_on: bool
    reading: bool  # not paused, no reconnect needed
    send_granted: bool
    wrote_before: bool  # the person sent mail to this exact address before


def before_text(facts: Facts, row: dict[str, Any], now: datetime) -> str | None:
    """The first rule that stops the reply without reading the mail; None when all pass."""
    checks = (
        ("not_allowed", not facts.allowed),
        ("type_off", not facts.type_on),
        ("not_received", row["direction"] != "received"),
        ("too_old", now - row["received_at"] > MAX_AGE),
        ("paused", not facts.reading),
        ("scope_missing", not facts.send_granted),
        ("new_address", not facts.wrote_before),
    )
    return next((code for code, failed in checks if failed), None)


def on_text(row: dict[str, Any], mail: mailrules.Message) -> str | None:
    """The rule that stops the reply on the mail's own text, as read now; None when both pass."""
    if mailrules.classify(mail).category not in ANSWERED:
        return "category"
    if inbox.draft_refusal(row, mail) is not None:
        return "reply_rules"
    return None


async def hold_reply(
    conn: AsyncConnection, kek: Kek, settings: Settings, who: Scope, mail_id: UUID, mail: Fetched
) -> None:
    """Called by the sync in its own transaction for each newly kept mail."""
    box = await outbox_repo.mailbox(conn, who, gmail.SEND)
    row = await outbox_repo.kept_mail(conn, who, mail_id)
    if box is None or row is None or row["thread_id"] is None:
        return
    kind = simple_kind(box["types"], mailrules.unquoted(mailrules.visible_text(mail.rules)))
    if kind is None:
        return
    facts = await _facts(conn, settings, who, row, box, type_on=True)
    found = [r for r in (before_text(facts, row, datetime.now(UTC)), on_text(row, mail.rules)) if r]
    if QUIET.intersection(found):
        return
    if not found and await outbox_repo.taken_today(conn, who) >= DAILY_CAP:
        found = ["daily_limit"]
    text = None if found else await _text(conn, who, row, kind)
    if not found and text is None:
        found = ["no_name"]
    outbox_id = uuid7()
    dek = await crypto.data_key(conn, kek, who.user_id)
    values = {
        "id": outbox_id,
        "mail_id": mail_id,
        "thread_id": row["thread_id"],
        "reply_type": kind,
        "body_enc": _seal(dek, text, who, outbox_id) if text else None,
        "status": "refused" if found else "held",
        "reason": found[0] if found else None,
        "hold_minutes": box["hold_minutes"],
    }
    if await outbox_repo.add(conn, who, values) is not None and found:
        await _log_refused(conn, who, outbox_id)


async def _facts(
    conn: AsyncConnection,
    settings: Settings,
    who: Scope,
    row: dict[str, Any],
    box: dict[str, Any],
    *,
    type_on: bool,
) -> Facts:
    email = await email_of(conn, who.user_id)
    return Facts(
        allowed=email is not None and email.lower() in settings.auto_reply_allowed_set,
        type_on=type_on,
        reading=box["reading"],
        send_granted=box["send_granted"],
        wrote_before=await outbox_repo.wrote_to_before(
            conn, who, row["from_address"], row["received_at"]
        ),
    )


async def _text(
    conn: AsyncConnection, who: Scope, row: dict[str, Any], kind: SimpleReply
) -> str | None:
    job = await repo.reply_job(conn, who, row["provider_id"], row["application_id"])
    _, name = await account_of(conn, who.user_id)
    return simple_reply(kind, job["title"] if job else None, job["company"] if job else None, name)


def make_send_replies(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    kek: Kek,
    settings: Settings,
    http: httpx2.AsyncClient,
    *,
    sleep: Sleep = anyio.sleep,
) -> Callable[[Task], Awaitable[None]]:
    """The worker's task: send each held reply of one person whose Undo window has passed.
    http: how the worker talks to Google; tests pass a fake."""
    sender = _Sender(app_pool, queue_pool, kek, settings, http, sleep)

    async def send_replies(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        who = Scope(task.workspace_id, task.user_id)
        async with task_tx(app_pool, task) as conn:
            due = await outbox_repo.due(conn, who)
        for outbox_id in due:
            await sender.send(task, who, outbox_id)

    return send_replies


@dataclass(frozen=True)
class _Sender:
    app_pool: AsyncConnectionPool
    queue_pool: AsyncConnectionPool
    kek: Kek
    settings: Settings
    http: httpx2.AsyncClient
    sleep: Sleep

    async def send(self, task: Task, who: Scope, outbox_id: UUID) -> None:
        ready = await self._check(task, who, outbox_id)
        if ready is None:
            return
        row, token, text = ready
        async with self.queue_pool.connection() as conn:
            claimed = await outbox_repo.claim(conn, outbox_id, DAILY_CAP)
        if claimed != "sending":
            if claimed == "refused":
                async with task_tx(self.app_pool, task) as conn:
                    await _log_refused(conn, who, outbox_id)
            return
        reason, sent_id = await self._deliver(row, token, text)
        async with self.queue_pool.connection() as conn:
            await outbox_repo.finish(conn, outbox_id, sent_id, reason)
        async with task_tx(self.app_pool, task) as conn:
            if reason == "needs_reconnect":
                run = {"result": "reconnect", "at": datetime.now(UTC).isoformat()}
                await repo.needs_reconnect(conn, who, run)
            if sent_id is None:
                await _log_refused(conn, who, outbox_id)
            else:
                await _log(conn, who, outbox_id, "mail.auto_reply_sent", "ok")
                if row["application_id"] is not None:
                    await _note_on_application(conn, self.kek, who, row, notice(row, text))

    async def _check(
        self, task: Task, who: Scope, outbox_id: UUID
    ) -> tuple[dict[str, Any], str, str] | None:
        """Every rule that needs no Gmail call, again; a refusal is stored here. Returns the row,
        the refresh token and the reply text when the reply may go on."""
        async with task_tx(self.app_pool, task) as conn:
            row = await outbox_repo.one(conn, who, outbox_id)
            box = await outbox_repo.mailbox(conn, who, gmail.SEND)
            account = await repo.account(conn, self.kek, who)
            if row is None or row["status"] != "held":
                return None
            if box is None or account is None:
                reason: str | None = "paused"
            else:
                type_on = row["reply_type"] in box["types"]
                facts = await _facts(conn, self.settings, who, row, box, type_on=type_on)
                reason = before_text(facts, row, datetime.now(UTC))
            if reason is not None or account is None:
                await outbox_repo.stop(conn, who, outbox_id, "refused", reason or "paused")
                await _log_refused(conn, who, outbox_id)
                return None
            dek = await crypto.data_key(conn, self.kek, who.user_id)
        return row, account.refresh_token, _unseal(dek, row["body_enc"], who, outbox_id)

    async def _deliver(
        self, row: dict[str, Any], refresh_token: str, text: str
    ) -> tuple[str | None, str | None]:
        """(None, Gmail's id of the sent reply), or (a reason code, None). The mail is read again
        and every rule on its text runs again; the send itself is tried once."""
        try:
            token = await access_token(self.settings, self.http, refresh_token)
            mailbox = Gmail(self.http, token, self.sleep)
            reason = await _recheck(mailbox, row)
            if reason is not None:
                return reason, None
            found = await drafts.original(mailbox, row["provider_id"])
            raw = drafts.reply(
                row["from_address"], row["subject"], text, found[1] if found else None
            )
            if found is None or raw is None:
                return ("mail_gone" if found is None else "bad_address"), None
            return None, await drafts.send(mailbox, raw, row["thread_id"])
        except ReconnectNeededError:
            return "needs_reconnect", None
        except drafts.ScopeMissingError:
            return "scope_missing", None
        except GmailBusyError, GmailError, httpx2.HTTPError:
            return "gmail_failed", None


async def _recheck(mailbox: Gmail, row: dict[str, Any]) -> str | None:
    """The rules on the mail as Gmail has it now, and on its thread: a draft there or a reply
    by hand after this mail stops the send."""
    fresh = await mailbox.message(row["provider_id"])
    if fresh is None:
        return "mail_gone"
    if mailrules.address_of(fresh.rules.sender)[1].lower() != row["from_address"].lower():
        return "mail_changed"
    if (reason := on_text(row, fresh.rules)) is not None:
        return reason
    thread = await mailbox.get(f"/threads/{row['thread_id']}", {"format": "minimal"})
    messages = [m for m in (thread or {}).get("messages") or [] if isinstance(m, dict)]
    ids = [m.get("id") for m in messages]
    if any(DRAFT in (m.get("labelIds") or []) for m in messages):
        return "drafting"
    after = messages[ids.index(row["provider_id"]) + 1 :] if row["provider_id"] in ids else []
    if any(SENT in (m.get("labelIds") or []) for m in after):
        return "already_replied"
    return None


async def enqueue_due(queue_pool: AsyncConnectionPool) -> int:
    """One send task per person with due replies; the queue's (kind, key) rule stops doubles."""
    async with queue_pool.connection() as conn:
        queued = 0
        for workspace_id, user_id in await outbox_repo.owners_due(conn):
            key = f"mail-reply:{workspace_id}:{user_id}"
            task = NewTask(TASK_KIND, key, {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


async def replies(
    pool: AsyncConnectionPool,
    kek: Kek,
    settings: Settings,
    who: Principal,
    cursor: str | None,
    limit: int,
) -> MailOutboxListOut:
    """Newest first. Raises NotAllowedError off the founders list."""
    if not await service.may_auto_reply(pool, settings, who):
        raise NotAllowedError
    after = read_cursor(cursor) if cursor else None
    scope = Scope(who.workspace_id, who.user_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await outbox_repo.page(conn, scope, after, limit + 1)
        dek = await crypto.data_key(conn, kek, who.user_id)
    last = rows[limit - 1] if len(rows) > limit else None
    return MailOutboxListOut(
        items=[_out(dek, scope, r) for r in rows[:limit]],
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


async def undo(
    pool: AsyncConnectionPool, kek: Kek, settings: Settings, who: Principal, outbox_id: UUID
) -> MailOutboxOut:
    """The held reply is never sent. Raises NotAllowedError off the founders list,
    NotFoundError when it is not this person's, ReplyNotHeldError once it was decided."""
    if not await service.may_auto_reply(pool, settings, who):
        raise NotAllowedError
    scope = Scope(who.workspace_id, who.user_id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await outbox_repo.one(conn, scope, outbox_id) is None:
            raise NotFoundError
        if not await outbox_repo.stop(conn, scope, outbox_id, "undone", None):
            raise ReplyNotHeldError
        row = await outbox_repo.one(conn, scope, outbox_id)
        if row is None:
            raise NotFoundError
        out = _out(await crypto.data_key(conn, kek, who.user_id), scope, row)
    await legal_log.record(
        "mail.auto_reply_undone",
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="mail_outbox",
        object_id=outbox_id,
    )
    return out


async def _note_on_application(
    conn: AsyncConnection, kek: Kek, who: Scope, row: dict[str, Any], told: str
) -> None:
    """In its own savepoint: a note that fails never takes the sent reply's legal-log row with
    it."""
    try:
        async with conn.transaction():
            await system_note(conn, kek, who.workspace_id, row["application_id"], told, row["id"])
    except psycopg.Error, crypto.UnreadableError:
        logger.warning(
            "mail.auto_reply_note_failed",
            extra={"outbox_id": str(row["id"]), "application_id": str(row["application_id"])},
        )


def notice(row: dict[str, Any], text: str) -> str:
    """What a sent reply did, in the same words on its application's timeline and in the Outbox.
    The address, not a name: a kept mail stores only the address."""
    about = f" about the {row['job_title']} role" if row["job_title"] else ""
    return f"We replied to {row['from_address']}{about}. What we said: {said(text)}"


def _out(dek: bytes, who: Scope, row: dict[str, Any]) -> MailOutboxOut:
    sealed = row["body_enc"]
    text = _unseal(dek, sealed, who, row["id"]) if sealed else None
    stuck = row["status"] == "sending" and datetime.now(UTC) - row["decided_at"] > STUCK_AFTER
    return MailOutboxOut(
        id=row["id"],
        mail_id=row["mail_id"],
        reply_type=row["reply_type"],
        status=row["status"],
        reason=row["reason"],
        reason_text=MAY_HAVE_BEEN_SENT if stuck else REASONS.get(row["reason"] or ""),
        to_address=row["from_address"],
        subject=row["subject"],
        text=text,
        notice=notice(row, text) if row["status"] == "sent" and text else None,
        created_at=row["created_at"],
        send_after=row["send_after"],
        decided_at=row["decided_at"],
        sent_at=row["sent_at"],
    )


async def _log_refused(conn: AsyncConnection, who: Scope, outbox_id: UUID) -> None:
    await _log(conn, who, outbox_id, "mail.auto_reply_refused", "denied")


async def _log(
    conn: AsyncConnection, who: Scope, outbox_id: UUID, action: str, result: legal_log.Result
) -> None:
    await legal_log.record_in(
        conn,
        action,
        result,
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="mail_outbox",
        object_id=outbox_id,
    )


def _seal(dek: bytes, text: str, who: Scope, outbox_id: UUID) -> bytes:
    return repo.seal(dek, text, who, "mail_outbox", "body_enc", outbox_id)


def _unseal(dek: bytes, sealed: bytes, who: Scope, outbox_id: UUID) -> str:
    return repo.unseal(dek, sealed, who, "mail_outbox", "body_enc", outbox_id)

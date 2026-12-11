"""Mail sync (task kind "mail.sync"): read a connected mailbox's new mail and keep the job mail.

The scheduler queues a sync for each connected mailbox every few minutes (setting
mail_sync_minutes), right after it is connected, when the person presses "Sync now", and again
at once while ids are left over. Paused mailboxes are skipped. A sync:
1. opens the sealed refresh token and asks Google for an access token; a refused grant marks the
   mailbox "needs reconnect" and it is not synced again until the person connects it again;
2. finds new mail: the history ids left over from the last run, else Gmail's history since the
   last sync. The first time (and when Gmail no longer has history that old) it takes Gmail's
   current history id, then lists the last 24 months (setting mail_window_months), received and
   sent, as older
   mail to read (backfill ids, oldest first, with how many were listed, so Settings can show how
   far it has got). Drafts are never listed;
3. reads at most `cap` ids, new mail first, then older mail, oldest first, so new mail never
   waits for a year to be read and a year is read over many runs: the From,
   To and Subject lines first, the whole mail only when those look like job mail, or the sender
   or the thread is one the person already has job mail from. The whole mail goes to the
   mail-to-jobs parser and the mail rules. Only job mail is kept (sealed, with its category and its
   application): mail that holds a job, mail the rules sort as job mail, and replies in a thread
   already kept. Mail the person sent is read in full only when it went to someone who sent or
   got job mail before (or a company they applied to), is in a job thread, or its subject looks
   like job mail; it is kept, with no text at all, when the rules agree, and it never makes jobs.
   A mail that cannot be read or parsed is skipped and counted (its id only). The history id moves
   once no new mail is left, while older mail may still be left. A newly kept mail that a
   turned-on automatic reply type fits is held in the outbox (outbox.py), never sent from here.
Between full syncs a quick check (task kind "mail.check", every mail_quick_check_seconds) asks
only Gmail's history since the last sync. New mail there (or history too old) queues the full
sync at once; otherwise only the check time moves. A busy Gmail rests the quick checks for that
mailbox for a while; the full sync keeps its own schedule either way.
No network call happens inside a database transaction, and no link in a mail is ever opened.
Kept job mail stays until the person deletes it. Someone who chose a keep time (90 days or 1
year) has older mail deleted by the scheduler (mail_forget_by_keep_time()): the rows, their
suggestions, and the only stored mail text (a vendor requirement's, sealed). The time counts from
when CareerOS stored the mail, so mail a year old read today gets the whole time.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

import anyio
import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api import mailrules
from careeros_api.identity import Principal
from careeros_api.mail import inbox, outbox, repo, signals
from careeros_api.mail.inbox import Kept
from careeros_api.mail.reader import (
    Fetched,
    FirstLook,
    Gmail,
    GmailBusyError,
    ReconnectNeededError,
    Sleep,
    access_token,
)
from careeros_api.mail.repo import Scope
from careeros_api.mailjobs import Message, is_hotlist, jobs_from_mail, might_hold_jobs
from careeros_api.mailjobs.message import body_text
from careeros_api.platform.crypto import Kek
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import task_tx
from careeros_api.profile import service as profile_service
from careeros_api.settings import Settings

__all__ = [
    "CHECK_KIND",
    "TASK_KIND",
    "GmailBusyError",
    "enqueue_due_checks",
    "enqueue_due_syncs",
    "forget_old",
    "make_check_mail",
    "make_sync_mail",
]

TASK_KIND = "mail.sync"
CHECK_KIND = "mail.check"
CHECK_REST = timedelta(minutes=10)
MAX_MESSAGES = 200
HOTLIST_NAME = (
    "Your name is on this vendor's hotlist. Vendors mass-mail hotlists to clients. "
    "If you did not agree to this, ask the vendor to remove you."
)
MAX_SKIPPED_IDS = 50
SKIP_ALERT_EVERY = 10

logger = logging.getLogger(__name__)


async def enqueue_due_syncs(queue_pool: AsyncConnectionPool, every_minutes: int) -> int:
    """One task per due mailbox; the queue's (kind, key) rule stops doubles while one waits."""
    async with queue_pool.connection() as conn:
        cur = await conn.execute(
            "SELECT workspace_id, user_id FROM mail_syncs_due(%s)", (every_minutes,)
        )
        queued = 0
        for workspace_id, user_id in await cur.fetchall():
            queued += (
                await queue.enqueue(conn, _sync_task(Scope(workspace_id, user_id))) is not None
            )
    return queued


async def enqueue_due_checks(queue_pool: AsyncConnectionPool, every_seconds: int) -> int:
    """One quick check per due mailbox; its own (kind, key) means never two for one mailbox."""
    async with queue_pool.connection() as conn:
        cur = await conn.execute(
            "SELECT workspace_id, user_id FROM mail_checks_due(%s)", (every_seconds,)
        )
        queued = 0
        for workspace_id, user_id in await cur.fetchall():
            key = f"mail-check:{workspace_id}:{user_id}"
            task = NewTask(CHECK_KIND, key, {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def _sync_task(who: Scope) -> NewTask:
    return NewTask(
        TASK_KIND, f"mail:{who.workspace_id}:{who.user_id}", {}, who.workspace_id, who.user_id
    )


async def forget_old(queue_pool: AsyncConnectionPool) -> int:
    """Deletes kept job mail stored longer ago than its owner's chosen keep time, signals and
    all (nothing for people who keep it until they delete it); returns how many."""
    async with queue_pool.connection() as conn:
        cur = await conn.execute("SELECT mail_forget_by_keep_time()")
        row = await cur.fetchone()
    return int(row[0]) if row else 0


@dataclass
class Run:
    """One run's reading: the job mail found, what was done, and why it stopped early."""

    kept: list[Kept] = field(default_factory=list)
    threads: set[str] = field(default_factory=set)  # of job mail kept before or in this run
    senders: set[str] = field(default_factory=set)  # who sent the person job mail before
    name: tuple[str, str] | None = None  # the person's first and last name, when both are known
    done: int = 0
    skipped: list[str] = field(default_factory=list)
    skip_errors: set[str] = field(default_factory=set)
    stopped: Exception | None = None

    def record(self) -> dict[str, object]:
        """No mail content: the result, counts, Gmail ids of skipped mail, an error kind."""
        result = "ok"
        if self.stopped is not None:
            result = "busy" if isinstance(self.stopped, GmailBusyError) else "error"
        elif self.skipped:
            result = "skipped"
        return {
            "result": result,
            "at": datetime.now(UTC).isoformat(),
            "skipped": len(self.skipped),
            "skipped_ids": self.skipped[:MAX_SKIPPED_IDS],
            "error": type(self.stopped).__name__ if self.stopped else None,
        }


def make_sync_mail(
    app_pool: AsyncConnectionPool,
    kek: Kek,
    settings: Settings,
    http: httpx2.AsyncClient,
    *,
    cap: int = MAX_MESSAGES,
    sleep: Sleep = anyio.sleep,
) -> Callable[[Task], Awaitable[None]]:
    """http: how the worker talks to Google; tests pass a fake."""

    async def sync_mail(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        who = Scope(task.workspace_id, task.user_id)
        async with task_tx(app_pool, task) as conn:
            account = await repo.account(conn, kek, who)
        if account is None:
            return
        try:
            gmail = Gmail(http, await access_token(settings, http, account.refresh_token), sleep)
            new, next_history_id, backfill, listed = await _to_read(
                gmail, account, settings.mail_window_months
            )
            first = new[:cap]
            run = await _read(gmail, app_pool, kek, task, who, first + backfill[: cap - len(first)])
        except ReconnectNeededError:
            async with task_tx(app_pool, task) as conn:
                await repo.needs_reconnect(
                    conn, who, {"result": "reconnect", "at": datetime.now(UTC).isoformat()}
                )
            return
        async with task_tx(app_pool, task) as conn:
            if not await repo.still_connected(conn, who, account.id):
                return  # disconnected meanwhile: keep nothing from this run
            for kept in run.kept:
                mail_id = await inbox.keep(conn, kek, who, kept)
                if mail_id is not None:
                    await outbox.hold_reply(conn, kek, settings, who, mail_id, kept.mail)
            finished = run.stopped is None
            new_done = min(run.done, len(first))
            streak = await repo.progress(
                conn,
                who,
                new[new_done:],
                next_history_id,
                run.record(),
                finished=finished,
                backfill=backfill[run.done - new_done :],
                listed=listed,
                started=account.history_id,
            )
        _alert_on_repeated_skips(run, who, streak, settings.mail_skip_alert_runs)
        if run.stopped is not None:
            raise run.stopped  # what was read is kept; the queue tries the rest again later

    return sync_mail


def make_check_mail(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    kek: Kek,
    settings: Settings,
    http: httpx2.AsyncClient,
) -> Callable[[Task], Awaitable[None]]:
    """The quick check: a token and one history call (two Gmail quota units), nothing read."""

    async def check_mail(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        who = Scope(task.workspace_id, task.user_id)
        async with task_tx(app_pool, task) as conn:
            account = await repo.account(conn, kek, who)
        if account is None or account.history_id is None:
            return
        try:
            token = await access_token(settings, http, account.refresh_token)
            found = await Gmail(http, token, _busy_now).added_since(account.history_id)
        except ReconnectNeededError:
            async with task_tx(app_pool, task) as conn:
                await repo.needs_reconnect(
                    conn, who, {"result": "reconnect", "at": datetime.now(UTC).isoformat()}
                )
            return
        except GmailBusyError:
            async with task_tx(app_pool, task) as conn:
                await repo.rest_quick_checks(conn, who, datetime.now(UTC) + CHECK_REST)
            return
        if found is None or found[0]:
            async with queue_pool.connection() as conn:
                await queue.enqueue(conn, _sync_task(who))
        async with task_tx(app_pool, task) as conn:
            await repo.quick_checked(conn, who)

    return check_mail


async def _busy_now(_: float) -> None:
    """A quick check never waits out a busy Gmail: it rests until a later round instead."""
    raise GmailBusyError


def _alert_on_repeated_skips(run: Run, who: Scope, streak: int, threshold: int) -> None:
    """One error when the streak reaches the threshold, then one every 10 more runs: enough for an
    alert rule to fire without flooding it. Error kinds only, never mail content or ids."""
    if run.skipped and streak >= threshold and (streak - threshold) % SKIP_ALERT_EVERY == 0:
        logger.error(
            "mail.skips_repeat",
            extra={
                "user_id": str(who.user_id),
                "streak": streak,
                "errors": sorted(run.skip_errors),
            },
        )


async def _to_read(
    gmail: Gmail, account: repo.Account, months: int
) -> tuple[list[str], str, list[str], int | None]:
    """New mail (history ids left over from the last run, or history since the last sync) and
    the history id it leads to; older mail still to read; and how many a new listing
    found (None when nothing was listed). A listing replaces older mail left from before."""
    if account.pending_ids and account.history_id:
        history_id = account.pending_history_id or account.history_id
        return account.pending_ids, history_id, account.backfill_ids, None
    found = await gmail.added_since(account.history_id) if account.history_id else None
    if found is not None:
        return *found, account.backfill_ids, None
    # Taken before listing, so mail that arrives meanwhile comes in through history next run.
    history_id = await gmail.history_id()
    ids = await gmail.recent(months)
    # Mail left waiting before a "Read older mail again" is read first, not behind the window.
    waiting = set(account.pending_ids)
    return account.pending_ids, history_id, [i for i in ids if i not in waiting], len(ids)


async def _read(
    gmail: Gmail,
    app_pool: AsyncConnectionPool,
    kek: Kek,
    task: Task,
    who: Scope,
    ids: list[str],
) -> Run:
    async with task_tx(app_pool, task) as conn:
        seen = await repo.known(conn, who, ids)
        threads, senders = await repo.known_contacts(conn, who)
    me = await profile_service.fill_snapshot(
        app_pool, kek, Principal(who.user_id, who.workspace_id, b"")
    )
    run = Run(threads=threads, senders=senders, name=_name(me.first_name, me.last_name))
    for provider_id in ids:
        try:
            if provider_id not in seen:
                await _read_one(gmail, provider_id, run)
        except ReconnectNeededError:
            raise
        except (GmailBusyError, httpx2.HTTPError) as exc:
            run.stopped = exc
            break
        except Exception as exc:  # one bad mail must not stop the whole mailbox
            run.skipped.append(provider_id)
            run.skip_errors.add(type(exc).__name__)
            logger.warning(
                "mail.message_skipped",
                extra={"message_id": provider_id, "error": type(exc).__name__},
            )
        run.done += 1
    return run


async def _read_one(gmail: Gmail, provider_id: str, run: Run) -> None:
    look = await gmail.first_look(provider_id)
    if look is None or not _worth_reading(look, run):
        return
    mail = await gmail.message(provider_id)
    if mail is None:
        return
    if mail.sent:
        _read_sent(mail, run)
        return
    jobs = jobs_from_mail(mail.message)
    found = signals.read(mail.rules)
    # A vendor's hotlist offers consultants, not a job, whatever words it uses.
    job_mail = bool(jobs) or (found.category != "unknown" and not is_hotlist(mail.message))
    if not jobs and run.name and is_hotlist(mail.message) and _names_me(mail.message, run.name):
        found = replace(found, category="unknown", reason=HOTLIST_NAME)
    elif not job_mail:
        if mail.thread_id is None or mail.thread_id not in run.threads:
            return  # not job mail: never stored
        found = replace(found, category="unknown", reason=signals.THREAD_REPLY)
    run.kept.append(Kept(mail, jobs, found))
    if mail.thread_id:
        run.threads.add(mail.thread_id)
    run.senders.add(mailrules.address_of(mail.message.sender)[1])


def _name(first: str | None, last: str | None) -> tuple[str, str] | None:
    """Both names, or None: a short or half name would match too much."""
    first, last = (first or "").strip(), (last or "").strip()
    return (first, last) if first and last and len(first) + len(last) >= 4 else None


def _names_me(msg: Message, name: tuple[str, str]) -> bool:
    """A hotlist that lists the person: "First Last" or "Last, First" as whole words, in the
    subject or the first 20,000 characters of the body. The text is only searched, never obeyed."""
    first, last = (re.escape(n) for n in name)
    pattern = rf"(?<!\w)(?:{first}[\s|]+{last}|{last}\s*,\s*{first})(?!\w)"
    return re.search(pattern, f"{msg.subject}\n{body_text(msg)}"[:20_000], re.I) is not None


def _read_sent(mail: Fetched, run: Run) -> None:
    """Mail the person sent is kept when it went to a job contact, is in a job thread, or the
    rules read it as job mail; it never makes jobs or suggests what the rules would for a reply
    received."""
    address = mailrules.address_of(mail.message.sender)[1]
    if not (
        (mail.thread_id is not None and mail.thread_id in run.threads)
        or signals.known_sender(address, run.senders)
        or mailrules.classify(mail.rules).category != "unknown"
    ):
        return
    run.kept.append(Kept(mail, [], signals.SENT))
    if mail.thread_id:
        run.threads.add(mail.thread_id)
    run.senders.add(address)


def _worth_reading(look: FirstLook, run: Run) -> bool:
    if look.thread_id is not None and look.thread_id in run.threads:
        return True
    if look.sent:
        to = mailrules.address_of(look.to)[1]
        return signals.known_sender(to, run.senders) or mailrules.worth_reading(
            look.to, look.subject
        )
    address = mailrules.address_of(look.sender)[1]
    return (
        signals.known_sender(address, run.senders)
        or might_hold_jobs(look.sender, look.subject)
        or mailrules.worth_reading(look.sender, look.subject)
    )

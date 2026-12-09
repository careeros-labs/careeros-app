"""Mail sync (task kind "mail.sync"): read a connected mailbox's new mail and keep the job mail.

The scheduler queues a sync for each connected mailbox every few minutes (setting
mail_sync_minutes), right after it is connected, and when the person presses "Sync now". A sync:
1. opens the sealed refresh token and asks Google for an access token; a refused grant marks the
   mailbox "needs reconnect" and it is not synced again until the person connects it again;
2. lists new mail: Gmail's history since the last sync, or the last 14 days the first time (and
   when Gmail no longer has history that old); at most `cap` messages a run;
3. reads each message (format=full) and hands it to the mail-to-jobs parser. Only mail that holds
   a job is kept: vendor requirements and board alerts, sealed. Other mail is dropped unread by
   anyone. Job mail older than 90 days is deleted.
No network call happens inside a database transaction, and no link in a mail is ever opened.
"""

from collections.abc import Awaitable, Callable

import anyio
import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api.mail import repo
from careeros_api.mail.reader import (
    Fetched,
    Gmail,
    GmailBusyError,
    ReconnectNeededError,
    Sleep,
    access_token,
)
from careeros_api.mail.repo import Scope
from careeros_api.mailjobs import MailJob, jobs_from_mail
from careeros_api.platform.crypto import Kek
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import task_tx
from careeros_api.settings import Settings

__all__ = ["TASK_KIND", "GmailBusyError", "enqueue_due_syncs", "make_sync_mail"]

TASK_KIND = "mail.sync"
MAX_MESSAGES = 200

type Kept = tuple[Fetched, list[MailJob]]


async def enqueue_due_syncs(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, every_minutes: int
) -> int:
    """One task per due mailbox; the queue's (kind, key) rule stops doubles while one waits."""
    async with app_pool.connection() as conn:
        cur = await conn.execute(
            "SELECT workspace_id, user_id FROM mail_syncs_due(%s)", (every_minutes,)
        )
        due = await cur.fetchall()
    queued = 0
    async with queue_pool.connection() as conn:
        for workspace_id, user_id in due:
            task = NewTask(TASK_KIND, f"mail:{workspace_id}:{user_id}", {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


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
            history_id, kept, busy = await _read_new(
                Gmail(http, await access_token(settings, http, account.refresh_token), sleep),
                app_pool,
                task,
                who,
                account,
                cap,
            )
        except ReconnectNeededError:
            async with task_tx(app_pool, task) as conn:
                await repo.needs_reconnect(conn, who)
            return
        async with task_tx(app_pool, task) as conn:
            for mail, jobs in kept:
                await repo.keep(conn, kek, who, mail, jobs)
            await repo.forget_old(conn, who)
            if busy is None:
                await repo.synced(conn, who, history_id)
        if busy is not None:
            raise busy  # what was read is kept; the queue tries the rest again later

    return sync_mail


async def _read_new(
    gmail: Gmail,
    app_pool: AsyncConnectionPool,
    task: Task,
    who: Scope,
    account: repo.Account,
    cap: int,
) -> tuple[str, list[Kept], GmailBusyError | None]:
    """The new history id, the new job mail, and whether Gmail stopped us part way."""
    found = await gmail.added_since(account.history_id, cap) if account.history_id else None
    if found is None:
        history_id = await gmail.history_id()
        found = await gmail.recent(cap), history_id
    ids, history_id = found
    async with task_tx(app_pool, task) as conn:
        seen = await repo.known(conn, who, ids)
    kept: list[Kept] = []
    try:
        for provider_id in ids:
            mail = None if provider_id in seen else await gmail.message(provider_id)
            if mail and (jobs := jobs_from_mail(mail.message)):
                kept.append((mail, jobs))
    except GmailBusyError as exc:
        return history_id, kept, exc
    return history_id, kept, None

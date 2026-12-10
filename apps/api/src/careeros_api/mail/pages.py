"""Read an alert-only job's own board page (task kind "jobs.read_alert_page").

A job-alert mail gives only title, company, place and a link rebuilt on the board's own host.
The scheduler queues one task per workspace that has such jobs not read yet, while the mailbox
that sent them is connected and not paused. A task reads at most PER_RUN pages, oldest first:
- only on the alert boards' own hosts, through safe_fetch, never redirected to another host;
- one request per host every HOST_GAP seconds, for all workers together (rate_counters);
- the page's JobPosting block (JSON-LD) gives the text and fields, else its visible text;
- 404 or 410: the job is gone and closed. 401, 403, 429, 503 or a sign-in wall: that board rests
  for this workspace (at least HOST_REST, longer when the board asks) and is not asked again in
  this run; we never try to get around it. Any other failure is tried again later, at most
  MAX_TRIES times in all.
No network call happens inside a database transaction. The page is data, never instructions.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import UUID

import anyio
import httpx2
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import capture
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.facts import board_fields
from careeros_api.jobs.schemas import CapturedPostingIn
from careeros_api.jobs.text import html_to_text
from careeros_api.mail import repo
from careeros_api.mailjobs import BOARD_HOSTS, posting_on, visible_text
from careeros_api.platform import limits
from careeros_api.platform.errors import AppError, UrlNotAllowedError
from careeros_api.platform.net import make_client, safe_fetch
from careeros_api.platform.net.fetch import Resolver, resolve
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import task_tx
from careeros_api.sources.service import retry_after

TASK_KIND = "jobs.read_alert_page"
PER_RUN = 10
RUN_SECONDS = 90.0
HOST_GAP = 5  # seconds between two requests to one board host
HOST_REST = timedelta(minutes=30)
MAX_TRIES = 3
RETRY_AFTER = timedelta(hours=1)  # doubled after each failed try
PAGE_BYTES = 3_000_000
MIN_TEXT = 300  # less visible text than this is a sign-in wall or an error page, not a job
_BLOCKED = {401, 403, 429, 503}
_GONE = {404, 410}
_WALL = re.compile(r"authwall|login|signin|sign-in|checkpoint|captcha", re.IGNORECASE)
_TURN_KEY = b"alert job pages"  # hides nothing: a board's host name is public

# host -> None when it is our turn, else the seconds to wait
Turn = Callable[[str], Awaitable[int | None]]
Sleep = Callable[[float], Awaitable[None]]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Outcome:
    state: str  # read, gone, blocked, not_a_job, error
    found: capture.Captured | None = None
    final: bool = False  # never asked again
    rest: timedelta | None = None  # the whole board waits this long


async def enqueue_due(queue_pool: AsyncConnectionPool) -> int:
    """One task per workspace with alert pages due; the queue's (kind, key) rule stops doubles."""
    async with queue_pool.connection() as conn:
        # shortcut: one person per workspace (the earliest alert), so in a shared workspace the
        # others' pages wait while that person has some due; key the task per person if needed.
        cur = await conn.execute("SELECT workspace_id, user_id FROM alert_pages_due()")
        queued = 0
        for workspace_id, user_id in await cur.fetchall():
            task = NewTask(TASK_KIND, f"pages:{workspace_id}", {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def host_turn(app_pool: AsyncConnectionPool) -> Turn:
    async def turn(host: str) -> int | None:
        key = limits.key_for(_TURN_KEY, "alert_page", host)
        return await limits.take(app_pool, key, 1, HOST_GAP)

    return turn


def make_read_alert_pages(
    app_pool: AsyncConnectionPool,
    http: httpx2.AsyncClient | None = None,
    *,
    resolver: Resolver = resolve,
    turn: Turn | None = None,
    cap: int = PER_RUN,
    sleep: Sleep = anyio.sleep,
) -> Callable[[Task], Awaitable[None]]:
    """http, resolver, turn and sleep: tests pass fakes."""
    client = http or make_client()
    my_turn = turn or host_turn(app_pool)

    async def read_alert_pages(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        async with task_tx(app_pool, task) as conn:
            due = await repo.due_alert_pages(conn, task.workspace_id, cap)
        deadline = anyio.current_time() + RUN_SECONDS
        resting: set[str] = set()
        for job in due:
            host = urlsplit(job.url).hostname or ""
            if host in resting:
                continue
            if host not in BOARD_HOSTS:
                outcome = Outcome("blocked", final=True)
            elif await _wait_turn(my_turn, host, deadline, sleep):
                outcome = await _read(client, resolver, job, host)
            else:
                break
            async with task_tx(app_pool, task) as conn:
                await _store(conn, task.workspace_id, job, host, outcome)
            if outcome.rest is not None:
                resting.add(host)
            logger.info("mail.alert_page", extra={"job_id": str(job.id), "state": outcome.state})

    return read_alert_pages


async def _wait_turn(turn: Turn, host: str, deadline: float, sleep: Sleep) -> bool:
    while (wait := await turn(host)) is not None:
        if anyio.current_time() + wait > deadline:
            return False
        await sleep(wait)
    return anyio.current_time() < deadline


async def _read(
    client: httpx2.AsyncClient, resolver: Resolver, job: repo.AlertPage, host: str
) -> Outcome:
    try:
        fetched = await safe_fetch(
            client, job.url, max_bytes=PAGE_BYTES, resolver=resolver, hosts=frozenset({host})
        )
    except UrlNotAllowedError:
        return Outcome("blocked")  # a redirect off the board
    except AppError, httpx2.TransportError:
        return Outcome("error")
    now = datetime.now(UTC)
    if fetched.status in _GONE:
        return Outcome("gone", final=True)
    if fetched.status in _BLOCKED or _WALL.search(urlsplit(fetched.url).path):
        asked = retry_after(fetched.retry_after, now) or timedelta(0)
        return Outcome("blocked", rest=max(asked, HOST_REST))
    if fetched.status != 200:
        return Outcome("error")
    try:
        found = _job_text(job, fetched.body.decode("utf-8", "replace"), now)
    except Exception:  # an untrusted page: any surprise is a failed try, never a task retry loop
        logger.warning("mail.alert_page_unreadable", extra={"job_id": str(job.id)})
        return Outcome("error")
    return Outcome("read", found, final=True) if found else Outcome("not_a_job")


def _job_text(job: repo.AlertPage, page: str, now: datetime) -> capture.Captured | None:
    """The job with the page's text and fields; the alert's title, company and place stay when
    the page does not give them."""
    posting = posting_on(page) or CapturedPostingIn()
    pasted = None
    if not html_to_text(posting.description).strip():
        pasted = visible_text(page)
        if len(pasted) < MIN_TEXT:
            return None
    place = posting.location or ", ".join(board_fields(job.facts).get("locations", ()))
    posting = posting.model_copy(update={"title": job.title, "location": place or None})
    found = capture.read(job.key, job.url, posting, pasted, now)
    if found is not None and "company_as_given" in job.facts:
        found.facts.setdefault("company_as_given", job.facts["company_as_given"])
    return found


async def _store(
    conn: AsyncConnection, workspace_id: UUID, job: repo.AlertPage, host: str, outcome: Outcome
) -> None:
    now = datetime.now(UTC)
    if outcome.found is not None:
        found = outcome.found
        await jobs_repo.refresh_private_job(conn, workspace_id, job.id, found.job, found.facts)
    tries = job.tries + 1
    next_at = None
    if not outcome.final and tries < MAX_TRIES:
        next_at = now + max(outcome.rest or timedelta(0), RETRY_AFTER * 2 ** (tries - 1))
    await repo.set_alert_page(conn, workspace_id, job.id, outcome.state, tries, next_at)
    if outcome.rest is not None:
        await repo.rest_alert_host(conn, workspace_id, host, now + outcome.rest)

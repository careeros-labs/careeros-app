"""Read boards: one queue task per board, so one failing board never stops the others.

A board that fails is recorded on the board and the task still finishes; only database errors are
raised, so the queue retries them.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from uuid import UUID

import anyio
import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo as jobs_repo
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError
from careeros_api.platform.net import make_client, safe_fetch
from careeros_api.platform.net.fetch import Fetched, Resolver, resolve
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.sources import repo
from careeros_api.sources.readers import BadExtractionError, board_url, parse_board_url
from careeros_api.sources.readers.common import BoardRead, Fetch, ReadBudgetSpentError
from careeros_api.sources.readers.common import BoardReadError as BoardReadError  # old home

TASK_KIND = "ingest.board"
READ_EVERY = {"hot": timedelta(minutes=15), "normal": timedelta(hours=8), "cold": timedelta(days=7)}
PAUSE_AFTER_FAILURES = 6
MAX_WAIT = timedelta(hours=24)
# One read of one board (book backend.md section 9: Workday 1 request a second, at most 120 a read).
MAX_REQUESTS = 60  # Workday: 10 list pages and 50 job texts
READ_SECONDS = 90.0  # checked before each request; each request also stops after 15 s
PAUSE_SECONDS = 1.0  # between the requests of one read

logger = logging.getLogger(__name__)


async def add_board(ingest_pool: AsyncConnectionPool, url: str, company: str, tier: str) -> UUID:
    reader, slug = parse_board_url(url)
    if tier not in READ_EVERY:
        raise ValueError(f"tier must be one of {sorted(READ_EVERY)}")
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, company)
        # One stored form per board, so ".../acme" and ".../acme/" are the same board.
        canonical = board_url(reader.name, slug)
        host = httpx2.URL(reader.api_url(slug)).host  # Workday's host differs per company
        return await repo.add_board(conn, company_id, reader.name, canonical, host, tier)


async def add_boards(
    ingest_pool: AsyncConnectionPool, rows: list[dict[str, str]], tier: str
) -> tuple[int, list[str]]:
    """Adds a list of {company, url}; returns how many were new and the links that were skipped:
    no company name, or a site we cannot read yet. Boards we already have are left alone, so a
    re-run never wakes up boards that were paused after repeated failures."""
    added, skipped = 0, []
    for row in rows:
        url, company = str(row.get("url", "")), str(row.get("company", "")).strip()
        try:
            if not company:
                raise ValueError("no company name")
            reader, slug = parse_board_url(url)
        except ValueError:
            skipped.append(url)
            continue
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            company_id = await jobs_repo.ensure_company(conn, company)
            host = httpx2.URL(reader.api_url(slug)).host
            canonical = board_url(reader.name, slug)
            added += await repo.add_new_board(conn, company_id, reader.name, canonical, host, tier)
    return added, skipped


async def read_all_now(ingest_pool: AsyncConnectionPool) -> int:
    """Every active board becomes due. Facts are part of each job's content hash, so the next
    read re-writes stored jobs with the current rules. Boards resting after errors stay resting."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        return await repo.make_all_due(conn)


async def enqueue_due_boards(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, limit: int = 500
) -> int:
    """Queues every due board once; the queue's (kind, key) rule stops doubles."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        board_ids = await repo.due_boards(conn, limit)
    queued = 0
    async with queue_pool.connection() as conn:
        for board_id in board_ids:
            task = NewTask(TASK_KIND, f"board:{board_id}", {"board_id": str(board_id)})
            queued += await queue.enqueue(conn, task) is not None
    return queued


def make_read_board(
    ingest_pool: AsyncConnectionPool,
    client: httpx2.AsyncClient | None = None,
    resolver: Resolver = resolve,
    pause: float = PAUSE_SECONDS,
) -> Callable[[Task], Awaitable[None]]:
    http = client or make_client()

    async def read_board(task: Task) -> None:
        board_id = UUID(str(task.payload["board_id"]))
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            board = await repo.get_board(conn, board_id)
        now = datetime.now(UTC)
        if board is None or board.status != "active" or (board.backoff_until or now) > now:
            return
        reader, slug = parse_board_url(board.url)
        known: frozenset[str] = frozenset()
        if reader.paged is not None:
            async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
                known = await jobs_repo.board_job_ids(conn, board.id)
        fetch = _fetcher(http, resolver, reader.max_bytes, pause)
        try:
            # No transaction is open while we wait on the network.
            if reader.paged is not None:
                got = await reader.paged(fetch, slug, known, now)
            else:
                got = BoardRead(reader.parse(await fetch("GET", reader.api_url(slug), None)))
        except (BoardReadError, BadExtractionError, AppError, httpx2.TransportError) as exc:
            await _record_failure(ingest_pool, board, exc)
            return
        except Exception as exc:  # untrusted board data: any surprise is a bad read, never a loop
            await _record_failure(ingest_pool, board, BadExtractionError(type(exc).__name__))
            return
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            counts = await jobs_repo.upsert_postings(
                conn, (board.id, board.company_id, reader.name), got.postings, now
            )
            await jobs_repo.mark_seen(conn, reader.name, got.seen_ids, now)
            # A cut list cannot show that a job is gone. shortcut: a cut read still moves
            # last_ok_at, so a job it missed expires after one more full miss, not two; keep a
            # separate last_full_read_at if that ever matters.
            expired = 0
            if got.complete:
                expired = await jobs_repo.expire_missing(conn, board.id, board.last_ok_at)
            await repo.record_ok(conn, board.id, now, READ_EVERY[board.tier])
        logger.info(
            "board.read",
            extra={
                "board_id": str(board.id),
                "new": counts.new,
                "changed": counts.changed,
                "seen": counts.seen + len(got.seen_ids),
                "complete": got.complete,
                "expired": expired,
            },
        )

    return read_board


def failure_wait(exc: Exception, fail_count: int) -> tuple[str, timedelta]:
    """How long a board rests after a failed read, and the short code we store."""
    if isinstance(exc, BoardReadError) and exc.code in ("http_429", "http_503"):
        wait = max(exc.retry_after or timedelta(0), timedelta(minutes=30))
        return exc.code, min(wait, MAX_WAIT)
    if isinstance(exc, BoardReadError) and exc.code in ("http_401", "http_403"):
        return exc.code, MAX_WAIT
    code = exc.code if isinstance(exc, BoardReadError | AppError) else type(exc).__name__
    return code, min(MAX_WAIT, timedelta(minutes=5) * 2**fail_count)


def retry_after(value: str | None, now: datetime) -> timedelta | None:
    """Retry-After as seconds or an HTTP date, capped at 24 hours."""
    if not value:
        return None
    if value.strip().isdigit():
        # Cap the number first: a huge value would overflow timedelta.
        return timedelta(seconds=min(int(value), int(MAX_WAIT.total_seconds())))
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    return min(max(when - now, timedelta(0)), MAX_WAIT)


def _fetcher(http: httpx2.AsyncClient, resolver: Resolver, max_bytes: int, pause: float) -> Fetch:
    """One read's requests: each through safe_fetch, at most MAX_REQUESTS within READ_SECONDS."""
    sent = 0
    deadline = anyio.current_time() + READ_SECONDS

    async def fetch(method: str, url: str, body: dict[str, Any] | None) -> bytes:
        nonlocal sent
        if sent >= MAX_REQUESTS or anyio.current_time() >= deadline:
            raise ReadBudgetSpentError
        if sent:
            await anyio.sleep(pause)
        sent += 1
        fetched = await safe_fetch(
            http, url, max_bytes=max_bytes, resolver=resolver, method=method, json_body=body
        )
        return _body(fetched)

    return fetch


def _body(fetched: Fetched) -> bytes:
    if fetched.status == 200:
        return fetched.body
    raise BoardReadError(
        f"http_{fetched.status}", retry_after(fetched.retry_after, datetime.now(UTC))
    )


async def _record_failure(pool: AsyncConnectionPool, board: repo.Board, exc: Exception) -> None:
    code, wait = failure_wait(exc, board.fail_count)
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await repo.record_failure(conn, board.id, code, wait, PAUSE_AFTER_FAILURES)
    logger.warning("board.read_failed", extra={"board_id": str(board.id), "error": code})

"""Read boards: one queue task per board, so one failing board never stops the others.

A board that fails is recorded on the board and the task still finishes; only database errors are
raised, so the queue retries them.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from uuid import UUID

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

TASK_KIND = "ingest.board"
READ_EVERY = {"hot": timedelta(minutes=15), "normal": timedelta(hours=8), "cold": timedelta(days=7)}
PAUSE_AFTER_FAILURES = 6
MAX_WAIT = timedelta(hours=24)

logger = logging.getLogger(__name__)


class BoardReadError(Exception):
    def __init__(self, code: str, retry_after: timedelta | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


async def add_board(ingest_pool: AsyncConnectionPool, url: str, company: str, tier: str) -> UUID:
    reader, slug = parse_board_url(url)
    if tier not in READ_EVERY:
        raise ValueError(f"tier must be one of {sorted(READ_EVERY)}")
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, company)
        # One stored form per board, so ".../acme" and ".../acme/" are the same board.
        canonical = board_url(reader.name, slug)
        return await repo.add_board(conn, company_id, reader.name, canonical, reader.host, tier)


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
        try:
            # No transaction is open while we wait on the network.
            fetched = await safe_fetch(
                http, reader.api_url(slug), max_bytes=reader.max_bytes, resolver=resolver
            )
            postings = reader.parse(_body(fetched))
        except (BoardReadError, BadExtractionError, AppError, httpx2.TransportError) as exc:
            await _record_failure(ingest_pool, board, exc)
            return
        except Exception as exc:  # untrusted board data: any surprise is a bad read, never a loop
            await _record_failure(ingest_pool, board, BadExtractionError(type(exc).__name__))
            return
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            counts = await jobs_repo.upsert_postings(
                conn, (board.id, board.company_id, reader.name), postings, now
            )
            expired = await jobs_repo.expire_missing(conn, board.id, board.last_ok_at)
            await repo.record_ok(conn, board.id, now, READ_EVERY[board.tier])
        logger.info(
            "board.read",
            extra={
                "board_id": str(board.id),
                "new": counts.new,
                "changed": counts.changed,
                "seen": counts.seen,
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

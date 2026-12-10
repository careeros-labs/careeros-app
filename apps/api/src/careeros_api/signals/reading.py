"""The award reader's day: the scheduler queues it once a day, the worker reads and stores."""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError
from careeros_api.platform.net import make_client
from careeros_api.platform.net.fetch import Resolver, resolve
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.signals import awards, usaspending
from careeros_api.sources.readers.common import BoardReadError, ReadBudgetSpentError
from careeros_api.sources.service import PAUSE_SECONDS, HostSpacing, failure_wait, fetcher

TASK_KIND = "read_awards"
SOURCE = "usaspending"
MAX_BYTES = 2_000_000  # a page of 100 awards is about 50 kB

logger = logging.getLogger(__name__)


async def enqueue_due(ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool) -> bool:
    """Moves the next read a day ahead before queueing, so a slow worker never gets two."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute(
            "UPDATE signal_sources SET next_read_at = now() + interval '1 day'"
            " WHERE name = %s AND next_read_at <= now() RETURNING name",
            (SOURCE,),
        )
        due = await cur.fetchone() is not None
    if due:
        async with queue_pool.connection() as conn:
            await queue.enqueue(conn, NewTask(TASK_KIND, SOURCE, {}))
    return due


def make_read_awards(
    ingest_pool: AsyncConnectionPool,
    client: httpx2.AsyncClient | None = None,
    resolver: Resolver = resolve,
    pause: float = PAUSE_SECONDS,
) -> Callable[[Task], Awaitable[None]]:
    http = client or make_client()
    spacing = HostSpacing(pause)

    async def read_awards(task: Task) -> None:
        fetch = fetcher(http, resolver, MAX_BYTES, spacing)
        try:
            # No transaction is open while we wait on the network.
            found = await usaspending.read(fetch, datetime.now(UTC).date())
        except (BoardReadError, ReadBudgetSpentError, AppError, httpx2.TransportError) as exc:
            # Recorded, not raised: the next try is tomorrow's read, never a retry storm.
            await _record(ingest_pool, failure_wait(exc, 0)[0])
            return
        await awards.store(ingest_pool, found)
        await _record(ingest_pool, None)
        logger.info("awards.read", extra={"awards": len(found)})

    return read_awards


async def _record(ingest_pool: AsyncConnectionPool, error: str | None) -> None:
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        await conn.execute(
            "UPDATE signal_sources SET last_error = %s,"
            " last_ok_at = CASE WHEN %s::text IS NULL THEN now() ELSE last_ok_at END"
            " WHERE name = %s",
            (error and error[:100], error, SOURCE),
        )
    if error:
        logger.warning("awards.read_failed", extra={"error": error})

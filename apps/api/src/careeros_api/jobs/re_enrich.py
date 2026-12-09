"""Re-enrich stored jobs after the fact rules change, in batches through the task queue.

Runs as careeros_ingest, so it sees and writes public jobs only.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task

TASK_KIND = "jobs.re_enrich"
BATCH = 200

logger = logging.getLogger(__name__)


async def enqueue(queue_pool: AsyncConnectionPool) -> bool:
    """Starts a run; False when a started run is still waiting or running."""
    async with queue_pool.connection() as conn:
        return await queue.enqueue(conn, NewTask(TASK_KIND, "start", {})) is not None


async def batch(ingest_pool: AsyncConnectionPool, size: int) -> int:
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        return await repo.re_enrich(conn, size, datetime.now(UTC))


def make_handler(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, size: int = BATCH
) -> Callable[[Task], Awaitable[None]]:
    async def re_enrich(task: Task) -> None:
        written = await batch(ingest_pool, size)
        logger.info("jobs.re_enriched", extra={"jobs": written})
        if written == size:
            # Keyed on this task, so a retry of it never queues a second follower.
            async with queue_pool.connection() as conn:
                await queue.enqueue(conn, NewTask(TASK_KIND, f"after:{task.id}", {}))

    return re_enrich

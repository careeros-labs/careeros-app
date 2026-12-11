"""Meaning vectors for public jobs, made in batches through the task queue.

Runs as careeros_ingest, so it sees and writes public jobs only. The model runs in a thread
outside any transaction: it is CPU work that can take seconds per batch.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.platform import embed
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task

TASK_KIND = "jobs.embed"
# About 10 s of CPU on a laptop for long postings; the lease is renewed while it runs.
BATCH = 64

logger = logging.getLogger(__name__)


async def enqueue(queue_pool: AsyncConnectionPool) -> bool:
    """Starts a run; False when a started run is still waiting or running."""
    async with queue_pool.connection() as conn:
        return await queue.enqueue(conn, NewTask(TASK_KIND, "start", {})) is not None


async def batch(ingest_pool: AsyncConnectionPool, embed_texts: embed.Embed, size: int) -> int:
    """Embeds up to `size` jobs; returns how many vectors were stored."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        jobs = await repo.jobs_to_embed(conn, embed.MODEL, size)
    if not jobs:
        return 0
    texts = [embed.job_text(job.title, job.company, job.text) for job in jobs]
    vectors = await anyio.to_thread.run_sync(embed_texts, texts)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        return await repo.save_job_vectors(
            conn, embed.MODEL, jobs, [embed.as_sql(v) for v in vectors], datetime.now(UTC)
        )


def make_handler(
    ingest_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    embed_texts: embed.Embed,
    size: int = BATCH,
) -> Callable[[Task], Awaitable[None]]:
    async def embed_jobs(task: Task) -> None:
        written = await batch(ingest_pool, embed_texts, size)
        logger.info("jobs.embedded", extra={"jobs": written})
        if written == size:
            # Keyed on this task, so a retry of it never queues a second follower.
            async with queue_pool.connection() as conn:
                await queue.enqueue(conn, NewTask(TASK_KIND, f"after:{task.id}", {}))

    return embed_jobs

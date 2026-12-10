"""Run tasks: claim one, keep its lease alive while the handler works, then finish or retry it."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid7

import anyio
import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx, system_tx
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import Task

Handler = Callable[[Task], Awaitable[None]]
BEAT_SECONDS = 15.0  # how often a worker writes its heartbeat

logger = logging.getLogger(__name__)


def new_worker_id() -> str:
    """Unique per process, so two workers on one host never share a lease."""
    return f"worker-{uuid7().hex}"


async def run_once(
    queue_pool: AsyncConnectionPool,
    handlers: Mapping[str, Handler],
    worker_id: str,
    lease: timedelta,
) -> bool:
    """Claims and runs one task. Returns False when nothing was due."""
    async with queue_pool.connection() as conn:
        task = await queue.claim(conn, list(handlers), worker_id, lease)
    if task is None:
        return False
    error, lease_kept = await _run_with_lease(queue_pool, task, handlers[task.kind], lease)
    if not lease_kept:
        # Someone else holds the task now; touching it would undo their work.
        logger.warning("task.lease_lost", extra={"task_id": task.id, "kind": task.kind})
        return True
    async with queue_pool.connection() as conn:
        if error is None:
            if not await queue.finish(conn, task):
                logger.warning("task.lease_lost", extra={"task_id": task.id, "kind": task.kind})
        else:
            logger.warning(
                "task.failed",
                extra={"task_id": task.id, "kind": task.kind, "error": type(error).__name__},
            )
            await queue.fail(conn, task, error)
    return True


async def work(
    queue_pool: AsyncConnectionPool,
    handlers: Mapping[str, Handler],
    *,
    lease: timedelta = timedelta(seconds=60),
    idle: timedelta = timedelta(seconds=2),
) -> None:
    """The worker loop. When nothing is due it also sweeps tasks whose last worker vanished."""
    worker_id = new_worker_id()
    beat_at = -BEAT_SECONDS
    while True:
        try:
            if anyio.current_time() - beat_at >= BEAT_SECONDS:
                async with queue_pool.connection() as conn:
                    await queue.beat(conn, "worker")
                beat_at = anyio.current_time()
            if await run_once(queue_pool, handlers, worker_id, lease):
                continue
            async with queue_pool.connection() as conn:
                await queue.sweep(conn)
        except (psycopg.Error, OSError) as exc:  # e.g. the database restarts; keep the loop alive
            logger.warning("worker.loop_error", extra={"error": type(exc).__name__})
        await anyio.sleep(idle.total_seconds())


@asynccontextmanager
async def task_tx(app_pool: AsyncConnectionPool, task: Task) -> AsyncIterator[AsyncConnection]:
    """The transaction a handler works in, limited to the task's workspace by row-level security."""
    if task.user_id is not None:
        tx = scoped_tx(app_pool, user_id=task.user_id, workspace_id=task.workspace_id)
    else:
        tx = system_tx(app_pool, workspace_id=task.workspace_id)
    async with tx as conn:
        yield conn


async def _run_with_lease(
    queue_pool: AsyncConnectionPool, task: Task, handler: Handler, lease: timedelta
) -> tuple[Exception | None, bool]:
    """Runs the handler while renewing the lease every third of its length.

    If a renewal fails, the handler is cancelled. Returns (the handler's error, lease kept).
    """
    error: Exception | None = None
    lease_kept = True

    async with anyio.create_task_group() as group:

        async def run_handler() -> None:
            nonlocal error
            try:
                await handler(task)
            except Exception as exc:  # the runner is where task errors stop; it retries the task
                error = exc
            finally:
                group.cancel_scope.cancel()

        async def keep_lease() -> None:
            nonlocal lease_kept
            while True:
                await anyio.sleep(lease.total_seconds() / 3)
                try:
                    async with queue_pool.connection() as conn:
                        renewed = await queue.heartbeat(conn, task, lease)
                except psycopg.Error, OSError:
                    # We cannot prove we still hold the task, so stop as if we lost it.
                    renewed = False
                if not renewed:
                    lease_kept = False
                    group.cancel_scope.cancel()
                    return

        group.start_soon(keep_lease)
        group.start_soon(run_handler)
    return error, lease_kept

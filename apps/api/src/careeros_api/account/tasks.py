"""Worker side of account exports: the scheduler queues one task per waiting export
(account_work_due(), IDs only)."""

from datetime import UTC, datetime
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.account import repo, service
from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import Handler

EXPORT_KIND = "account.export"


async def enqueue_due(app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool) -> int:
    async with app_pool.connection() as conn:
        due = await repo.work_due(conn, service.EXPORT_GIVE_UP)
    queued = 0
    async with queue_pool.connection() as conn:
        for kind, row_id, workspace_id, user_id in due:
            if kind != "export":
                continue
            task = NewTask(EXPORT_KIND, f"export:{row_id}", {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def handlers(app_pool: AsyncConnectionPool, kek: Kek) -> dict[str, Handler]:
    async def export(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        # A worker acts for the person who asked; no session, so no session hash.
        who = Principal(user_id=task.user_id, workspace_id=task.workspace_id, session_hash=b"")
        export_id = UUID(task.key.removeprefix("export:"))
        body = await service.build_export(app_pool, kek, who, datetime.now(UTC))
        await service.store_export(app_pool, kek, who, export_id, body)

    return {EXPORT_KIND: export}

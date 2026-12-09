"""Worker side of account exports and deletions.

Each scheduler round wipes expired export files, then queues one task per waiting export and per
due deletion (account_work_due(), IDs only). Both run as careeros_queue: they see every person.
A deletion task carries no person or workspace of its own: erasing the person would otherwise
cascade-delete the very task row that is running.
"""

from datetime import UTC, datetime
from uuid import UUID

import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api.account import repo, service
from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import Handler

EXPORT_KIND = "account.export"
DELETE_KIND = "account.delete"


async def enqueue_due(queue_pool: AsyncConnectionPool) -> int:
    queued = 0
    async with queue_pool.connection() as conn:
        await repo.wipe_expired_exports(conn)
        due = await repo.work_due(conn, service.EXPORT_GIVE_UP)
        for kind, row_id, workspace_id, user_id in due:
            if kind == "export":
                task = NewTask(EXPORT_KIND, f"export:{row_id}", {}, workspace_id, user_id)
            else:
                ids = {"deletion_id": str(row_id), "user_id": str(user_id)}
                task = NewTask(DELETE_KIND, f"delete:{row_id}", ids)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def handlers(
    app_pool: AsyncConnectionPool, kek: Kek, google_http: httpx2.AsyncClient
) -> dict[str, Handler]:
    """google_http: how the worker asks Google to forget a mail grant; tests pass a fake."""

    async def export(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        # A worker acts for the person who asked; no session, so no session hash.
        who = Principal(user_id=task.user_id, workspace_id=task.workspace_id, session_hash=b"")
        export_id = UUID(task.key.removeprefix("export:"))
        body = await service.build_export(app_pool, kek, who, datetime.now(UTC))
        await service.store_export(app_pool, kek, who, export_id, body)

    async def delete(task: Task) -> None:
        ids = task.payload
        await service.erase_account(
            app_pool, kek, google_http, UUID(ids["deletion_id"]), UUID(ids["user_id"])
        )

    return {EXPORT_KIND: export, DELETE_KIND: delete}

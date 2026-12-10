"""SQL for the task queue. Every call runs as careeros_queue.

Each claim raises the task's lease_token. Heartbeat, finish and fail only work with the newest
token, so a worker whose lease ran out can never finish or retry a task someone else now holds.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

MAX_ERROR_LENGTH = 500


@dataclass(frozen=True)
class Task:
    id: int
    kind: str
    key: str
    workspace_id: UUID | None
    user_id: UUID | None
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    lease_token: int


@dataclass(frozen=True)
class NewTask:
    kind: str
    key: str
    payload: dict[str, Any]
    workspace_id: UUID | None = None
    user_id: UUID | None = None
    due_at: datetime | None = None
    max_attempts: int = 8


_CLAIM = """
UPDATE tasks
SET state = 'running', lease_until = now() + %(lease)s, worker_id = %(worker)s,
    attempts = attempts + 1, lease_token = lease_token + 1
WHERE id = (
  SELECT id FROM tasks
  WHERE kind = ANY(%(kinds)s) AND due_at <= now() AND attempts < max_attempts
    AND (state = 'ready' OR (state = 'running' AND lease_until < now()))
  ORDER BY due_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1)
RETURNING id, kind, key, workspace_id, user_id, payload, attempts, max_attempts, lease_token
"""

# Back off 30 s, 60 s, 120 s ... up to 6 hours, plus up to 10% jitter so retries do not bunch up.
# The cap is applied to the seconds first, so a large attempt count cannot overflow the interval.
_FAIL = """
UPDATE tasks
SET state = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'ready' END,
    due_at = now() + make_interval(secs => least(21600, 30 * 2 ^ (attempts - 1)))
                     * (1 + random() * 0.1),
    lease_until = NULL, last_error = %(error)s
WHERE id = %(id)s AND lease_token = %(token)s AND state = 'running'
"""


async def enqueue(conn: AsyncConnection, task: NewTask) -> int | None:
    """Queues a task; returns None when the same kind and key is already waiting or running."""
    cur = await conn.execute(
        "INSERT INTO tasks (kind, key, payload, workspace_id, user_id, due_at, max_attempts)"
        " VALUES (%s, %s, %s, %s, %s, coalesce(%s, now()), %s)"
        " ON CONFLICT (kind, key) WHERE state <> 'dead' DO NOTHING RETURNING id",
        (
            task.kind,
            task.key,
            Jsonb(task.payload),
            task.workspace_id,
            task.user_id,
            task.due_at,
            task.max_attempts,
        ),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def claim(
    conn: AsyncConnection, kinds: list[str], worker_id: str, lease: timedelta
) -> Task | None:
    async with conn.cursor(row_factory=class_row(Task)) as cur:
        await cur.execute(_CLAIM, {"kinds": kinds, "worker": worker_id, "lease": lease})
        return await cur.fetchone()


async def heartbeat(conn: AsyncConnection, task: Task, lease: timedelta) -> bool:
    cur = await conn.execute(
        "UPDATE tasks SET lease_until = now() + %s"
        " WHERE id = %s AND lease_token = %s AND state = 'running'",
        (lease, task.id, task.lease_token),
    )
    return cur.rowcount == 1


async def finish(conn: AsyncConnection, task: Task) -> bool:
    cur = await conn.execute(
        "DELETE FROM tasks WHERE id = %s AND lease_token = %s AND state = 'running'",
        (task.id, task.lease_token),
    )
    return cur.rowcount == 1


async def fail(conn: AsyncConnection, task: Task, error: BaseException) -> bool:
    """Schedules a retry, or marks the task dead on its last try.

    Only the exception's type is stored: its message may hold personal data.
    """
    name = type(error).__name__[:MAX_ERROR_LENGTH]
    cur = await conn.execute(_FAIL, {"id": task.id, "token": task.lease_token, "error": name})
    return cur.rowcount == 1


async def lease_is_current(conn: AsyncConnection, task: Task) -> bool:
    """Asked as careeros_app right before an outside action: do we still hold this task?"""
    cur = await conn.execute("SELECT task_lease_is_current(%s, %s)", (task.id, task.lease_token))
    row = await cur.fetchone()
    return bool(row and row[0])


async def sweep(conn: AsyncConnection) -> int:
    """Marks tasks dead whose worker vanished on their last allowed try."""
    cur = await conn.execute(
        "UPDATE tasks SET state = 'dead', last_error = 'lease lost at max attempts'"
        " WHERE state = 'running' AND lease_until < now() AND attempts >= max_attempts"
    )
    return cur.rowcount


async def beat(conn: AsyncConnection, name: str) -> None:
    """Says "still alive" for the worker or the scheduler, for the admin health card."""
    await conn.execute(
        "INSERT INTO worker_heartbeats (name, seen_at) VALUES (%s, now())"
        " ON CONFLICT (name) DO UPDATE SET seen_at = now()",
        (name,),
    )


async def lead(conn: AsyncConnection, name: str, holder: str, lease: timedelta) -> int | None:
    """Takes or renews a named lease. Returns its fencing token, or None if someone else leads."""
    cur = await conn.execute(
        "INSERT INTO leader_leases (name, holder, lease_until, token)"
        " VALUES (%(name)s, %(me)s, now() + %(lease)s, 1)"
        " ON CONFLICT (name) DO UPDATE SET holder = %(me)s, lease_until = now() + %(lease)s,"
        "   token = CASE WHEN leader_leases.holder = %(me)s"
        "                THEN leader_leases.token ELSE leader_leases.token + 1 END"
        " WHERE leader_leases.holder = %(me)s OR leader_leases.lease_until < now()"
        " RETURNING token",
        {"name": name, "me": holder, "lease": lease},
    )
    row = await cur.fetchone()
    return row[0] if row else None

"""Claim with a lease, renew it while working, retry with back-off, dead after too many tries."""

from datetime import timedelta
from pathlib import Path
from uuid import uuid7

import anyio
import psycopg
import pytest
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

import careeros_api
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import run_once, task_tx, work
from tests.conftest import World

pytestmark = pytest.mark.anyio

LEASE = timedelta(seconds=60)


def new_kind() -> str:
    """A fresh kind per test, so tests never claim each other's tasks."""
    return f"test.{uuid7().hex}"


async def add(pool: AsyncConnectionPool, task: NewTask) -> int | None:
    async with pool.connection() as conn:
        return await queue.enqueue(conn, task)


async def take(pool: AsyncConnectionPool, kind: str, worker: str = "w1") -> Task | None:
    async with pool.connection() as conn:
        return await queue.claim(conn, [kind], worker, LEASE)


def admin(admin_db: str, statement: str, kind: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(statement, (kind,))


def expire_leases(admin_db: str, kind: str) -> None:
    admin(
        admin_db, "UPDATE tasks SET lease_until = now() - interval '1 second' WHERE kind = %s", kind
    )


def task_row(admin_db: str, kind: str) -> tuple[object, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT state, last_error, extract(epoch FROM due_at - now())"
            " FROM tasks WHERE kind = %s",
            (kind,),
        ).fetchone()


async def test_nfr_08_claim_works_with_no_workspace_set(queue_pool: AsyncConnectionPool) -> None:
    kind = new_kind()
    task_id = await add(queue_pool, NewTask(kind, "k", {}))
    task = await take(queue_pool, kind)
    assert task is not None
    assert task.id == task_id
    assert (task.attempts, task.lease_token) == (1, 1)


async def test_nfr_08_same_kind_and_key_is_queued_once(queue_pool: AsyncConnectionPool) -> None:
    kind = new_kind()
    assert await add(queue_pool, NewTask(kind, "board:7", {})) is not None
    assert await add(queue_pool, NewTask(kind, "board:7", {})) is None
    assert await add(queue_pool, NewTask(kind, "board:8", {})) is not None


async def test_nfr_08_workers_claiming_at_the_same_moment_get_different_tasks(
    queue_pool: AsyncConnectionPool,
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "a", {}))
    await add(queue_pool, NewTask(kind, "b", {}))
    async with (
        queue_pool.connection() as one,
        queue_pool.connection() as two,
        one.transaction(),
        two.transaction(),
    ):
        first = await queue.claim(one, [kind], "w1", LEASE)
        second = await queue.claim(two, [kind], "w2", LEASE)
    assert first is not None
    assert second is not None
    assert first.id != second.id


async def test_nfr_08_finished_task_is_removed(queue_pool: AsyncConnectionPool) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    task = await take(queue_pool, kind)
    assert task is not None
    async with queue_pool.connection() as conn:
        assert await queue.finish(conn, task)
    assert await add(queue_pool, NewTask(kind, "k", {})) is not None


async def test_nfr_08_first_retry_waits_about_30_seconds_and_stores_only_the_type(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    task = await take(queue_pool, kind)
    assert task is not None
    async with queue_pool.connection() as conn:
        assert await queue.fail(conn, task, TimeoutError("ravi@example.com timed out"))
    row = task_row(admin_db, kind)
    assert row is not None
    state, error, wait = row
    assert (state, error) == ("ready", "TimeoutError")
    assert 28 <= float(str(wait)) <= 34


async def test_nfr_08_retry_wait_never_exceeds_six_hours_plus_jitter(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}, max_attempts=100))
    admin(admin_db, "UPDATE tasks SET attempts = 60 WHERE kind = %s", kind)
    task = await take(queue_pool, kind)
    assert task is not None
    async with queue_pool.connection() as conn:
        assert await queue.fail(conn, task, ValueError())
    row = task_row(admin_db, kind)
    assert row is not None
    assert 6 * 3600 - 5 <= float(str(row[2])) <= 6 * 3600 * 1.1 + 5


async def test_nfr_08_failing_on_the_last_try_ends_dead_and_frees_the_key(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}, max_attempts=1))
    task = await take(queue_pool, kind)
    assert task is not None
    async with queue_pool.connection() as conn:
        assert await queue.fail(conn, task, ValueError())
    row = task_row(admin_db, kind)
    assert row is not None
    assert row[0] == "dead"
    assert await add(queue_pool, NewTask(kind, "k", {})) is not None


async def test_nfr_08_task_whose_lease_runs_out_8_times_ends_dead(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    for attempt in range(1, 9):
        task = await take(queue_pool, kind)
        assert task is not None
        assert task.attempts == attempt
        expire_leases(admin_db, kind)
    assert await take(queue_pool, kind) is None
    async with queue_pool.connection() as conn:
        assert await queue.sweep(conn) >= 1
    row = task_row(admin_db, kind)
    assert row is not None
    assert row[0] == "dead"


async def test_nfr_08_worker_with_an_old_token_cannot_finish_or_extend(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    stale = await take(queue_pool, kind, "w1")
    expire_leases(admin_db, kind)
    fresh = await take(queue_pool, kind, "w2")
    assert stale is not None
    assert fresh is not None
    assert fresh.lease_token == stale.lease_token + 1
    async with queue_pool.connection() as conn:
        assert not await queue.heartbeat(conn, stale, LEASE)
        assert not await queue.finish(conn, stale)
        assert not await queue.fail(conn, stale, ValueError())
        assert await queue.finish(conn, fresh)


async def test_nfr_08_handler_can_check_its_lease_before_an_outside_action(
    queue_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    stale = await take(queue_pool, kind, "w1")
    assert stale is not None
    async with app_pool.connection() as conn:
        assert await queue.lease_is_current(conn, stale)
    expire_leases(admin_db, kind)
    fresh = await take(queue_pool, kind, "w2")
    assert fresh is not None
    async with app_pool.connection() as conn:
        assert not await queue.lease_is_current(conn, stale)
        assert await queue.lease_is_current(conn, fresh)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute("SELECT payload FROM tasks")  # only the status columns are open


async def test_nfr_09_queue_role_reads_only_the_queue(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with psycopg.connect(admin_db) as conn:
        readable = conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind = 'r'"
            " AND has_table_privilege('careeros_queue', c.oid, 'SELECT')"
        ).fetchall()
    # worker_heartbeats is the queue's own "still alive" row, never user data.
    assert {r[0] for r in readable} == {"tasks", "leader_leases", "worker_heartbeats"}
    async with queue_pool.connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(sql.SQL("SELECT 1 FROM {}").format(sql.Identifier("users")))


async def test_nfr_08_only_one_scheduler_leads_and_a_takeover_raises_the_token(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    name = f"scheduler.{uuid7().hex}"
    async with queue_pool.connection() as conn:
        assert await queue.lead(conn, name, "a", LEASE) == 1
        assert await queue.lead(conn, name, "b", LEASE) is None
        assert await queue.lead(conn, name, "a", LEASE) == 1
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE leader_leases SET lease_until = now() - interval '1 second' WHERE name = %s",
            (name,),
        )
    async with queue_pool.connection() as conn:
        assert await queue.lead(conn, name, "b", LEASE) == 2
        assert await queue.lead(conn, name, "a", LEASE) is None


async def test_nfr_08_runner_finishes_good_tasks_and_retries_failing_ones(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    ok_kind, bad_kind = new_kind(), new_kind()
    seen: list[str] = []

    async def ok(task: Task) -> None:
        seen.append(task.key)

    async def broken(task: Task) -> None:
        raise TimeoutError("contains private text that must not be stored")

    await add(queue_pool, NewTask(ok_kind, "job-1", {}))
    await add(queue_pool, NewTask(bad_kind, "job-2", {}))
    handlers = {ok_kind: ok, bad_kind: broken}
    assert await run_once(queue_pool, handlers, "w1", LEASE)
    assert await run_once(queue_pool, handlers, "w1", LEASE)
    assert not await run_once(queue_pool, handlers, "w1", LEASE)
    assert seen == ["job-1"]
    assert task_row(admin_db, ok_kind) is None
    row = task_row(admin_db, bad_kind)
    assert row is not None
    assert row[:2] == ("ready", "TimeoutError")


async def test_nfr_08_long_task_keeps_its_lease_and_runs_once(
    queue_pool: AsyncConnectionPool,
) -> None:
    kind = new_kind()
    lease = timedelta(seconds=0.6)
    runs: list[int] = []

    async def slow(task: Task) -> None:
        runs.append(task.lease_token)
        await anyio.sleep(1.5)

    await add(queue_pool, NewTask(kind, "k", {}))
    async with anyio.create_task_group() as group:
        group.start_soon(run_once, queue_pool, {kind: slow}, "w1", lease)
        await anyio.sleep(1.0)
        async with queue_pool.connection() as conn:
            assert await queue.claim(conn, [kind], "w2", lease) is None
    assert runs == [1]


async def test_nfr_08_handler_is_stopped_when_its_lease_is_taken(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    lease = timedelta(seconds=0.6)
    finished: list[bool] = []

    async def slow(task: Task) -> None:
        await anyio.sleep(2)
        finished.append(True)

    await add(queue_pool, NewTask(kind, "k", {}))
    taken = None
    async with anyio.create_task_group() as group:
        group.start_soon(run_once, queue_pool, {kind: slow}, "w1", lease)
        with anyio.fail_after(1.5):
            while (task_row(admin_db, kind) or ("ready",))[0] != "running":
                await anyio.sleep(0.02)
            # w1 renews its lease every 0.2 s, so expire and claim again until w2 wins one gap.
            while taken is None:
                expire_leases(admin_db, kind)
                async with queue_pool.connection() as conn:
                    taken = await queue.claim(conn, [kind], "w2", LEASE)
    assert finished == []


async def test_nfr_08_system_task_sees_its_workspace_without_a_user(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    task = Task(1, "k", "k", world.ravi.workspace_id, None, {}, 1, 8, 1)
    async with task_tx(app_pool, task) as conn:
        cur = await conn.execute("SELECT count(*) FROM memberships")
        assert await cur.fetchone() == (1,)


async def test_nfr_08_lease_check_uses_the_real_clock_inside_a_long_transaction(
    queue_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str
) -> None:
    kind = new_kind()
    await add(queue_pool, NewTask(kind, "k", {}))
    task = await take(queue_pool, kind)
    assert task is not None
    async with task_tx(app_pool, Task(task.id, kind, "k", None, None, {}, 1, 8, 1)) as conn:
        assert await queue.lease_is_current(conn, task)
        admin(
            admin_db,
            "UPDATE tasks SET lease_until = clock_timestamp() - interval '1 second'"
            " WHERE kind = %s",
            kind,
        )
        assert not await queue.lease_is_current(conn, task)


def test_only_the_task_runner_may_open_a_workspace_without_a_user() -> None:
    """system_tx skips the membership check, so request code must never reach it."""
    src = Path(careeros_api.__file__).parent
    users = {
        path.relative_to(src).as_posix()
        for path in src.rglob("*.py")
        if "system_tx" in path.read_text()
    }
    assert users == {
        "platform/db/__init__.py",
        "platform/db/session.py",
        "platform/worker/runner.py",
    }


async def test_co_adm_03_the_worker_loop_says_it_is_alive(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with psycopg.connect(admin_db) as conn:
        started = conn.execute("SELECT now()").fetchone()
    assert started is not None
    with anyio.move_on_after(0.5):
        await work(queue_pool, {}, idle=timedelta(seconds=0.05))
    with psycopg.connect(admin_db) as conn:
        seen = conn.execute(
            "SELECT seen_at FROM worker_heartbeats WHERE name = 'worker'"
        ).fetchone()
    assert seen is not None
    assert seen[0] >= started[0]

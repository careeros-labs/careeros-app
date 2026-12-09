"""Reading a board from end to end: fetch, parse, save, schedule, and resting after failures."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.worker.queue import Task
from careeros_api.sources import service
from careeros_api.sources.service import BoardReadError, failure_wait, retry_after

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"
PUBLIC_IP = "93.184.216.34"


async def resolver(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def web(
    status: int, body: bytes = b"", headers: dict[str, str] | None = None
) -> httpx2.AsyncClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            status, content=body, headers={"content-type": "application/json", **(headers or {})}
        )

    return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


async def new_board(ingest_pool: AsyncConnectionPool) -> UUID:
    slug = f"examplehealth{uuid7().hex[-12:]}"  # the end of a uuid7 is random, the start is time
    return await service.add_board(
        ingest_pool, f"https://jobs.lever.co/{slug}", f"Example Health {slug}", "normal"
    )


def task_for(board_id: UUID) -> Task:
    return Task(
        1, service.TASK_KIND, f"board:{board_id}", None, None, {"board_id": str(board_id)}, 1, 8, 1
    )


def board_row(admin_db: str, board_id: UUID) -> tuple[object, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT fail_count, last_error, backoff_until > now(), last_ok_at IS NOT NULL,"
            " (SELECT count(*) FROM jobs WHERE board_id = boards.id) FROM boards WHERE id = %s",
            (board_id,),
        ).fetchone()


async def test_co_src_05_a_good_read_saves_jobs_and_schedules_the_next(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    body = (FIXTURES / "lever_postings.json").read_bytes()
    read = service.make_read_board(ingest_pool, web(200, body), resolver)
    await read(task_for(board_id))
    assert board_row(admin_db, board_id) == (0, None, None, True, 2)


async def test_co_src_05_too_many_requests_rests_the_board_and_saves_nothing(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    read = service.make_read_board(ingest_pool, web(429, headers={"retry-after": "7200"}), resolver)
    await read(task_for(board_id))
    assert board_row(admin_db, board_id) == (1, "http_429", True, False, 0)


async def test_co_src_05_a_broken_answer_saves_nothing(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    read = service.make_read_board(ingest_pool, web(200, b'{"error": "gone"}'), resolver)
    await read(task_for(board_id))
    row = board_row(admin_db, board_id)
    assert row is not None
    assert row[0] == 1
    assert row[4] == 0


async def test_co_src_05_six_failures_in_a_row_pause_the_board(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    read = service.make_read_board(ingest_pool, web(500), resolver)
    for _ in range(6):
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE boards SET backoff_until = NULL WHERE id = %s", (board_id,))
        await read(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT status FROM boards WHERE id = %s", (board_id,)).fetchone() == (
            "paused",
        )


async def test_co_ing_04_scheduler_queues_each_due_board_once(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    first = await service.enqueue_due_boards(ingest_pool, queue_pool)
    again = await service.enqueue_due_boards(ingest_pool, queue_pool)
    assert first >= 1
    assert again == 0
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT count(*) FROM tasks WHERE key = %s", (f"board:{board_id}",)
        ).fetchone()
    assert rows == (1,)


async def test_co_ing_04_read_now_makes_every_active_board_due(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE boards SET next_read_at = now() + interval '8 hours' WHERE id = %s",
            (board_id,),
        )
    made_due = await service.read_all_now(ingest_pool)
    with psycopg.connect(admin_db) as conn:
        due = conn.execute(
            "SELECT next_read_at <= now() FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
    assert made_due >= 1
    assert due == (True,)


@pytest.mark.parametrize(
    ("error", "fails", "code", "wait"),
    [
        (BoardReadError("http_429", timedelta(seconds=60)), 0, "http_429", timedelta(minutes=30)),
        (BoardReadError("http_503", timedelta(hours=30)), 0, "http_503", timedelta(hours=24)),
        (BoardReadError("http_403"), 0, "http_403", timedelta(hours=24)),
        (BoardReadError("http_500"), 0, "http_500", timedelta(minutes=5)),
        (BoardReadError("http_500"), 3, "http_500", timedelta(minutes=40)),
        (BoardReadError("http_500"), 20, "http_500", timedelta(hours=24)),
    ],
)
def test_co_src_05_failure_waits(error: Exception, fails: int, code: str, wait: timedelta) -> None:
    assert failure_wait(error, fails) == (code, wait)


def test_retry_after_reads_seconds_and_dates() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    assert retry_after("120", now) == timedelta(seconds=120)
    assert retry_after("Thu, 10 Dec 2026 13:00:00 GMT", now) == timedelta(hours=1)
    assert retry_after("999999", now) == timedelta(hours=24)
    assert retry_after("soon", now) is None

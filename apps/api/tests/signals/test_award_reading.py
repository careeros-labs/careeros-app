"""The award reader runs once a day: queued by the scheduler, then fetch, store and record."""

import json
from collections.abc import Iterator
from contextlib import contextmanager

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.worker.queue import Task
from careeros_api.signals import reading

pytestmark = pytest.mark.anyio

PUBLIC_IP = "93.184.216.34"


async def resolver(host: str, port: int) -> list[str]:
    return [PUBLIC_IP]


def web(status: int, body: bytes = b"") -> httpx2.AsyncClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, content=body, headers={"content-type": "application/json"})

    return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


def a_task() -> Task:
    return Task(1, reading.TASK_KIND, "usaspending", None, None, {}, 1, 3, 1)


def source_row(admin_db: str) -> tuple[object, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT next_read_at > now() + interval '23 hours', last_ok_at IS NOT NULL, last_error"
            " FROM signal_sources WHERE name = 'usaspending'"
        ).fetchone()


@contextmanager
def due_now(admin_db: str) -> Iterator[None]:
    """The source row and the queue are shared, so each test starts due and leaves no task."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE signal_sources SET next_read_at = now() - interval '1 minute',"
            " last_ok_at = NULL, last_error = NULL WHERE name = 'usaspending'"
        )
    try:
        yield
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM tasks WHERE kind = %s", (reading.TASK_KIND,))
            conn.execute("DELETE FROM award_signals WHERE award_key LIKE 'CONT_AWD_READ_%'")


async def test_r_070_the_reader_is_queued_once_a_day(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with due_now(admin_db):
        first = await reading.enqueue_due(ingest_pool, queue_pool)
        again = await reading.enqueue_due(ingest_pool, queue_pool)
        with psycopg.connect(admin_db) as conn:
            queued = conn.execute(
                "SELECT count(*) FROM tasks WHERE kind = %s", (reading.TASK_KIND,)
            ).fetchone()
        due = source_row(admin_db)
    assert (first, again) == (True, False)
    assert queued == (1,)
    assert due is not None
    assert due[0] is True  # next read in a day


async def test_r_070_a_read_stores_the_awards_and_records_success(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    row = {
        "Recipient Name": "MEERA SYSTEMS",
        "Awarding Agency": "Department of Examples",
        "Description": "HELP DESK SUPPORT",
        "Award Amount": 420000.5,
        "Base Obligation Date": "2026-12-08",
        "generated_internal_id": "CONT_AWD_READ_1",
    }
    body = json.dumps({"results": [row], "page_metadata": {"hasNext": False}}).encode()
    with due_now(admin_db):
        handler = reading.make_read_awards(ingest_pool, web(200, body), resolver, pause=0)
        await handler(a_task())
        with psycopg.connect(admin_db) as conn:
            stored = conn.execute(
                "SELECT company, summary, amount_usd::text FROM award_signals"
                " WHERE award_key = 'CONT_AWD_READ_1'"
            ).fetchall()
        recorded = source_row(admin_db)
    assert stored == [("MEERA SYSTEMS", "Department of Examples: HELP DESK SUPPORT", "420000.50")]
    assert recorded is not None
    assert recorded[1:] == (True, None)


async def test_r_070_a_failed_read_is_recorded_and_waits_for_tomorrow(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with due_now(admin_db):
        handler = reading.make_read_awards(ingest_pool, web(500), resolver, pause=0)
        await handler(a_task())  # no retry storm: the next try is the next day's read
        recorded = source_row(admin_db)
    assert recorded is not None
    assert recorded[1:] == (False, "http_500")

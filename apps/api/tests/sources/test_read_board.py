"""Reading a board from end to end: fetch, parse, save, schedule, and resting after failures."""

import json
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


async def test_h3_a_browser_check_is_named_and_never_answered(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    check = web(403, b"<title>Just a moment...</title>", {"cf-mitigated": "challenge"})
    read = service.make_read_board(ingest_pool, check, resolver)
    await read(task_for(board_id))
    assert board_row(admin_db, board_id) == (1, "bot_check", True, False, 0)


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
    # The scheduler takes the 500 oldest due boards; other tests leave many, so put this one first.
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE boards SET next_read_at = now() - interval '10 years' WHERE id = %s",
            (board_id,),
        )
    first = await service.enqueue_due_boards(ingest_pool, queue_pool)
    again = await service.enqueue_due_boards(ingest_pool, queue_pool)
    assert first >= 1
    assert again == 0
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT count(*) FROM tasks WHERE key = %s", (f"board:{board_id}",)
        ).fetchone()
    assert rows == (1,)


async def test_co_src_04_a_board_list_is_added_once_and_unknown_sites_are_skipped(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    slug = f"listco{uuid7().hex[-8:]}"
    rows = [
        {"company": "List Co", "url": f"https://boards.greenhouse.io/{slug}"},
        {"company": "List Co", "url": f"https://boards.greenhouse.io/{slug}/"},
        {"company": "Other Co", "url": "https://careers.example.com/otherco"},
        {"company": "", "url": f"https://jobs.lever.co/{slug}"},
    ]
    added, skipped = await service.add_boards(ingest_pool, rows, "normal")
    with psycopg.connect(admin_db) as conn:
        conn.execute("UPDATE boards SET status = 'paused' WHERE url LIKE %s", (f"%{slug}%",))
    again, _ = await service.add_boards(ingest_pool, rows[:1], "normal")
    with psycopg.connect(admin_db) as conn:
        stored = conn.execute(
            "SELECT count(*), min(status) FROM boards WHERE url LIKE %s", (f"%{slug}%",)
        ).fetchone()
    assert (added, again) == (1, 0)
    assert skipped == ["https://careers.example.com/otherco", f"https://jobs.lever.co/{slug}"]
    assert stored == (1, "paused")  # one board, and a re-run does not wake a paused board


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
        (BoardReadError("bot_check"), 0, "bot_check", timedelta(hours=24)),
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


async def test_a_workday_board_is_read_page_by_page_through_the_safe_fetcher(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    tenant = f"acme{uuid7().hex[-12:]}"
    host = f"{tenant}.wd5.myworkdayjobs.com"
    board_id = await service.add_board(
        ingest_pool, f"https://{host}/en-US/External/job/x/Y_R-1", f"Acme {tenant}", "normal"
    )
    page = json.loads((FIXTURES / "workday_jobs_page1.json").read_text()) | {"total": 2}
    detail = (FIXTURES / "workday_detail.json").read_bytes()
    sent: list[tuple[str, str, str, object]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content) if request.method == "POST" else None
        sent.append((request.method, request.url.host, request.headers["host"], body))
        content = json.dumps(page).encode() if request.method == "POST" else detail
        return httpx2.Response(200, content=content, headers={"content-type": "application/json"})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read = service.make_read_board(ingest_pool, client, resolver, pause=0)
    await read(task_for(board_id))
    assert board_row(admin_db, board_id) == (0, None, None, True, 2)
    assert [(method, ip, host_header) for method, ip, host_header, _ in sent] == [
        ("POST", PUBLIC_IP, host),
        ("GET", PUBLIC_IP, host),
        ("GET", PUBLIC_IP, host),
    ]
    assert sent[0][3] == {"limit": 20, "offset": 0, "searchText": "", "appliedFacets": {}}
    with psycopg.connect(admin_db) as conn:
        stored = conn.execute(
            "SELECT b.url, b.host, j.url FROM boards b JOIN jobs j ON j.board_id = b.id"
            " WHERE b.id = %s ORDER BY j.title",
            (board_id,),
        ).fetchall()
    assert stored[0][:2] == (f"https://{host}/External", host)
    assert stored[0][2].startswith(f"https://{host}/External/job/")
    sent.clear()
    await read(task_for(board_id))  # both jobs are known now: the list only, no detail requests
    assert [method for method, *_ in sent] == ["POST"]


async def test_a_partial_workday_read_never_expires_jobs(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    tenant = f"acme{uuid7().hex[-12:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://{tenant}.wd1.myworkdayjobs.com/Careers", f"Acme {tenant}", "normal"
    )
    a, b = ({"title": t, "externalPath": f"/job/x/{t}_R-1"} for t in ("Kept", "Beyond"))
    answers = [{"total": 2, "jobPostings": [a, b]}]
    answers += [{"total": 3, "jobPostings": [a]}, {"jobPostings": []}] * 2  # list cut short twice

    def answer(request: httpx2.Request) -> httpx2.Response:
        content = json.dumps(answers.pop(0) if request.method == "POST" else {}).encode()
        return httpx2.Response(200, content=content, headers={"content-type": "application/json"})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read = service.make_read_board(ingest_pool, client, resolver, pause=0)
    for _ in range(3):
        await read(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT title, status FROM jobs WHERE board_id = %s ORDER BY title", (board_id,)
        ).fetchall()
    assert rows == [("Beyond", "active"), ("Kept", "active")]


async def test_one_read_sends_at_most_sixty_requests_and_stops_in_time(
    ingest_pool: AsyncConnectionPool, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant = f"acme{uuid7().hex[-12:]}"
    board_id = await service.add_board(
        ingest_pool, f"https://{tenant}.wd5.myworkdayjobs.com/Jobs", f"Acme {tenant}", "normal"
    )
    sent: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.method)
        n = len(sent)
        rows = [{"title": f"E{n}-{i}", "externalPath": f"/job/x/E_R-{n}-{i}"} for i in range(20)]
        content = {"total": 10**6, "jobPostings": rows} if request.method == "POST" else {}
        return httpx2.Response(200, json=content)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    assert (len(sent), sent.count("POST")) == (service.MAX_REQUESTS, 10)
    assert board_row(admin_db, board_id) == (0, None, None, True, 50)
    sent.clear()
    monkeypatch.setattr(service, "READ_SECONDS", 0.0)
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    assert sent == []


@pytest.mark.parametrize("value", ["\u00b2", "\u0661\u0662\u0660", "\uff11\uff12\uff10"])
def test_a_non_ascii_digit_retry_after_is_ignored(value: str) -> None:
    assert retry_after(value, datetime.now(UTC)) is None

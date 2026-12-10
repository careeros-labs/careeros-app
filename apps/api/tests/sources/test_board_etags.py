"""A board that sends an ETag is asked again with If-None-Match; a 304 means nothing changed, so
nothing is downloaded or parsed and its open jobs stay live."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.sources import service
from tests.sources.test_read_board import new_board, resolver, task_for

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent / "fixtures"


def lever_jobs() -> bytes:
    """The fixture's two jobs under ids of their own: the test database is shared, and a job id
    belongs to the first board that stored it."""
    rows = json.loads((FIXTURES / "lever_postings.json").read_bytes())
    tag = uuid7().hex[-12:]
    return json.dumps([row | {"id": f"{row['id']}-{tag}"} for row in rows]).encode()


class Web:
    """Answers each request in turn and keeps the If-None-Match it was sent."""

    def __init__(self, *answers: tuple[int, bytes, dict[str, str]]) -> None:
        self.answers = list(answers)
        self.asked_with: list[str | None] = []

    def client(self) -> httpx2.AsyncClient:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.asked_with.append(request.headers.get("if-none-match"))
            status, body, headers = self.answers.pop(0)
            return httpx2.Response(
                status, content=body, headers={"content-type": "application/json", **headers}
            )

        return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


def board_state(admin_db: str, board_id: UUID) -> tuple[object, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT etag, fail_count, last_error,"
            " (SELECT count(*) FROM jobs j WHERE j.board_id = b.id AND j.status = 'active'"
            "  AND j.last_seen_at = b.last_ok_at)"
            " FROM boards b WHERE id = %s",
            (board_id,),
        ).fetchone()


async def test_a_second_read_asks_with_the_etag_and_a_304_keeps_the_jobs_live(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    body = lever_jobs()
    web = Web((200, body, {"etag": 'W/"v1"'}), (304, b"", {}))
    read = service.make_read_board(ingest_pool, web.client(), resolver)
    await read(task_for(board_id))
    assert board_state(admin_db, board_id) == ('W/"v1"', 0, None, 2)
    await read(task_for(board_id))
    assert web.asked_with == [None, 'W/"v1"']
    # Nothing was parsed, yet both jobs were seen in this read, so they never expire for it.
    assert board_state(admin_db, board_id) == ('W/"v1"', 0, None, 2)


async def test_a_changed_board_answers_in_full_and_its_new_etag_is_kept(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    body = lever_jobs()
    web = Web((200, body, {"etag": '"v1"'}), (200, body, {"etag": '"v2"'}))
    read = service.make_read_board(ingest_pool, web.client(), resolver)
    await read(task_for(board_id))
    await read(task_for(board_id))
    assert web.asked_with == [None, '"v1"']
    assert board_state(admin_db, board_id) == ('"v2"', 0, None, 2)


async def test_an_etag_older_than_a_day_is_not_sent_so_each_board_is_read_in_full_daily(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    body = lever_jobs()
    web = Web((200, body, {"etag": '"v1"'}), (200, body, {}))
    read = service.make_read_board(ingest_pool, web.client(), resolver)
    await read(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE boards SET etag_at = %s WHERE id = %s",
            (datetime.now(UTC) - service.ETAG_FOR - timedelta(minutes=1), board_id),
        )
    await read(task_for(board_id))
    assert web.asked_with == [None, None]
    # The full answer came without an ETag, so none is kept.
    assert board_state(admin_db, board_id) == (None, 0, None, 2)


@pytest.mark.parametrize("etag", ['"' + "a" * 300 + '"', '"v1"\x1b[31m', "", "   "])
async def test_an_odd_etag_is_never_stored(
    ingest_pool: AsyncConnectionPool, admin_db: str, etag: str
) -> None:
    board_id = await new_board(ingest_pool)
    body = lever_jobs()
    web = Web((200, body, {"etag": etag}))
    await service.make_read_board(ingest_pool, web.client(), resolver)(task_for(board_id))
    assert board_state(admin_db, board_id) == (None, 0, None, 2)


async def test_a_304_nobody_asked_for_is_a_failed_read(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    web = Web((304, b"", {}))
    await service.make_read_board(ingest_pool, web.client(), resolver)(task_for(board_id))
    assert board_state(admin_db, board_id) == (None, 1, "http_304", 0)

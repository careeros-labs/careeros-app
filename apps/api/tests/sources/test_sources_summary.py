"""The sources summary counts the shared public boards. The test database is shared, so each test
reads the counts before and after adding its own boards. Fictional data."""

from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo as jobs_repo
from careeros_api.platform.db import scoped_tx
from careeros_api.sources.repo import BoardCounts
from careeros_api.sources.service import summary_out
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

URL = "/api/v1/sources/summary"


async def add_board(
    ingest_pool: AsyncConnectionPool,
    *,
    checked: bool,
    ok_at: datetime | None = None,
    fail_count: int = 0,
    status: str = "active",
) -> None:
    marker = uuid7().hex[-10:]
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, f"Example Bank {marker}")
        await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host, tier, status, fail_count,"
            " last_ok_at, last_checked_at, next_read_at)"
            " VALUES (%s, 'greenhouse', %s, 'x', 'normal', %s, %s, %s, %s, now())",
            (
                company_id,
                f"https://boards.greenhouse.io/{marker}",
                status,
                fail_count,
                ok_at,
                (ok_at or datetime.now(UTC)) if checked else None,
            ),
        )


def summary(email: str = "ravi@example.com") -> dict[str, object]:
    with signed_in_client(email) as client:
        response = client.get(URL)
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def change(before: dict[str, object], after: dict[str, object]) -> dict[str, int]:
    keys = ("boards", "read", "waiting", "failing")
    return {k: int(after[k]) - int(before[k]) for k in keys}  # type: ignore[call-overload]


async def test_each_kind_of_board_is_counted_where_it_belongs(
    world: World, ingest_pool: AsyncConnectionPool
) -> None:
    before = summary()
    soon = datetime.now(UTC) + timedelta(days=365)  # newer than any other test's read
    await add_board(ingest_pool, checked=True, ok_at=soon)  # read well
    await add_board(ingest_pool, checked=False)  # never read yet
    await add_board(ingest_pool, checked=True, fail_count=2)  # its last read failed
    await add_board(ingest_pool, checked=True, ok_at=soon, status="paused")  # not read any more
    after = summary()
    assert change(before, after) == {"boards": 3, "read": 2, "waiting": 1, "failing": 1}
    assert after["collecting"] is True
    # The newest good read is the active board's (the paused one has the same time on purpose).
    newest = datetime.fromisoformat(str(after["last_read_at"]))
    assert abs(newest - soon) < timedelta(seconds=1)


async def test_h7_every_person_gets_the_same_counts_of_public_boards(
    world: World, ingest_pool: AsyncConnectionPool
) -> None:
    await add_board(ingest_pool, checked=False)
    assert summary("ravi@example.com") == summary("meera@example.com")


def test_collecting_means_some_board_was_never_read() -> None:
    read_all = BoardCounts(boards=4, read=4, waiting=0, failing=1, last_read_at=None)
    one_left = BoardCounts(boards=4, read=3, waiting=1, failing=0, last_read_at=None)
    assert summary_out(read_all).collecting is False
    assert summary_out(one_left).collecting is True
    assert summary_out(BoardCounts(0, 0, 0, 0, None)).collecting is False

"""N8 end to end: the posting copy kept when the person applied, against the job as the board
shows it now. Only the person who applied sees it. Fictional people and jobs only."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from careeros_api.sources import repo as sources
from tests.conftest import World
from tests.receipts.test_receipts import application, fresh_email, move
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

APPLIED = "Spring Boot. Rate: $70-75/hr C2C. Hybrid, 2 days a week in Dallas, TX."
NOW = "Spring Boot. Onsite 5 days a week in Dallas, TX. W2 only, no C2C."


def changes_of(client: TestClient, app: dict[str, Any]) -> Any:
    return client.get(f"/api/v1/applications/{app['id']}/posting-changes")


async def board_reads_again(ingest_pool: AsyncConnectionPool, marker: str, text: str) -> None:
    """The board shows the Java job with new text; the other two jobs are gone from it."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute(
            "SELECT board_id, company_id, source, title, url FROM jobs WHERE source_job_id = %s",
            (f"{marker}-1",),
        )
        row = await cur.fetchone()
        assert row is not None
        board, company, source, title, url = row
        job = RawJob(source_job_id=f"{marker}-1", title=title, url=url, text=text)
        later = datetime.now(UTC) + timedelta(days=6)
        await repo.upsert_postings(conn, (board, company, source), [job], later)


async def board_drops_everything(ingest_pool: AsyncConnectionPool, marker: str) -> None:
    """A good read that no longer lists the jobs, in the order a board read does it."""
    at = datetime.now(UTC) + timedelta(days=30)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute(
            "SELECT board_id FROM jobs WHERE source_job_id = %s", (f"{marker}-1",)
        )
        row = await cur.fetchone()
        assert row is not None
        await repo.expire_missing(conn, row[0], at)
        await sources.record_ok(conn, row[0], at, timedelta(hours=1))


async def test_n8_changes_since_applying_are_quoted_with_dates(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text=APPLIED)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        move(client, app, "applied")
        same = changes_of(client, app).json()
        await board_reads_again(ingest_pool, marker, NOW)
        changed = changes_of(client, app).json()
        await board_drops_everything(ingest_pool, marker)
        closed = changes_of(client, app).json()
    assert (same["has_copy"], same["changes"]) == (True, [])
    assert same["applied_at"] is not None
    got = {c["field"]: (c["before"], c["after"]) for c in changed["changes"]}
    assert got == {
        "pay": ("$70-75/hr", None),
        "workplace": ("hybrid", "onsite"),
        "tax_terms": ("C2C", "No C2C, W2"),
    }
    pay = next(c for c in changed["changes"] if c["field"] == "pay")
    assert pay["before_quote"] == "Rate: $70-75/hr C2C."
    assert changed["checked_at"] > same["checked_at"]  # when the board showed the new text
    assert closed["changes"][-1] == {
        "field": "status",
        "before": "open",
        "after": "closed",
        "before_quote": None,
        "after_quote": None,
    }
    assert closed["checked_at"] == changed["checked_at"]  # last seen open
    assert closed["board_unchecked_since"] is None  # a healthy board: two missed reads


async def board_keeps_failing(ingest_pool: AsyncConnectionPool, marker: str) -> datetime:
    """The board was read fine once, then every read fails until it is paused."""
    ok_at = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        cur = await conn.execute(
            "SELECT board_id FROM jobs WHERE source_job_id = %s", (f"{marker}-1",)
        )
        row = await cur.fetchone()
        assert row is not None
        await sources.record_ok(conn, row[0], ok_at, timedelta(hours=1))
        await sources.record_failure(conn, row[0], "http_500", timedelta(hours=1), 1)
    return ok_at


async def test_n8_a_paused_board_is_never_called_a_closed_posting(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text=APPLIED)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        move(client, app, "applied")
        before = changes_of(client, app).json()
        ok_at = await board_keeps_failing(ingest_pool, marker)
        after = changes_of(client, app).json()
    assert before["board_unchecked_since"] is None
    assert after["changes"] == []  # the job row is expired, but we only failed to read it
    assert datetime.fromisoformat(after["board_unchecked_since"]) == ok_at


async def board_is_resumed(ingest_pool: AsyncConnectionPool, marker: str) -> None:
    """What an admin's resume does to the board; its jobs stay expired until a good read."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        await conn.execute(
            "UPDATE boards SET status = 'active', fail_count = 0, backoff_until = NULL,"
            " next_read_at = now() WHERE id = (SELECT board_id FROM jobs WHERE source_job_id = %s)",
            (f"{marker}-1",),
        )


async def test_n8_a_resumed_board_is_unknown_until_a_good_read_misses_the_job(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text=APPLIED)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        move(client, app, "applied")
        ok_at = await board_keeps_failing(ingest_pool, marker)
        await board_is_resumed(ingest_pool, marker)
        resumed = changes_of(client, app).json()
        await board_drops_everything(ingest_pool, marker)
        missed = changes_of(client, app).json()
    assert resumed["changes"] == []  # still expired, but no good read showed it gone
    assert datetime.fromisoformat(resumed["board_unchecked_since"]) == ok_at
    assert [c["field"] for c in missed["changes"]] == ["status"]
    assert missed["board_unchecked_since"] is None


async def test_n8_without_a_copy_from_applying_nothing_is_compared(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text=APPLIED)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)  # only saved: no copy was taken
        got = changes_of(client, app)
    assert got.status_code == 200
    assert (got.json()["has_copy"], got.json()["changes"]) == (False, [])


async def test_h7_only_the_person_who_applied_sees_the_changes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text=APPLIED)
    with signed_in_client("ravi@example.com") as ravi:
        app = application(ravi, marker)
        with signed_in_client("meera@example.com") as meera:
            stranger = changes_of(meera, app)
        ravi.cookies.clear()
        signed_out = changes_of(ravi, app)
    assert (stranger.status_code, stranger.json()["error"]["code"]) == (404, "not_found")
    assert signed_out.status_code == 401

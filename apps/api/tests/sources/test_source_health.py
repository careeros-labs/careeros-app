"""Source health: every public board with its state, plain reason and job counts. Fictional data."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from careeros_api.sources.service import plain_reason
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

HEALTH = "/api/v1/sources/health"
UPSTREAM = "Traceback <html>secret upstream body</html>"


async def board(
    ingest_pool: AsyncConnectionPool,
    company: str,
    jobs: int = 0,
    fail_count: int = 0,
    last_error: str | None = None,
    status: str = "active",
) -> UUID:
    """One board with `jobs` active public jobs; the failure columns set as given."""
    marker = uuid7().hex[-10:]
    now = datetime.now(UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, f"{company} {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host, tier, status, fail_count,"
            " last_error, last_ok_at, next_read_at)"
            " VALUES (%s, 'greenhouse', %s, 'x', 'hot', %s, %s, %s, %s, %s) RETURNING id",
            (
                company_id,
                f"https://boards.greenhouse.io/{marker}",
                status,
                fail_count,
                last_error,
                now - timedelta(hours=2),
                now + timedelta(minutes=30),
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        postings = [
            RawJob(f"{marker}-{n}", f"Analyst {n}", f"https://example.com/{marker}/{n}", "SQL.")
            for n in range(jobs)
        ]
        await jobs_repo.upsert_postings(conn, (row[0], company_id, f"gh-{marker}"), postings, now)
    return UUID(str(row[0]))


async def test_co_src_04_sources_show_state_reason_and_jobs(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    paused = await board(ingest_pool, "Alpha Paused", 0, 6, "http_503", "paused")
    failing = await board(ingest_pool, "Beta Failing", 1, 2, "http_429")
    ok_b = await board(ingest_pool, "Zeta Ok", 3)
    ok_a = await board(ingest_pool, "Gamma Ok", 2)
    leaky = await board(ingest_pool, "Delta Leaky", 0, 1, UPSTREAM)
    with signed_in_client("ravi@example.com") as client:
        response = client.get(HEALTH)
    assert response.status_code == 200
    assert UPSTREAM not in response.text
    mine = {ok_a, ok_b, failing, leaky, paused}
    rows = [row for row in response.json() if UUID(row["id"]) in mine]
    # ok, then failing, then paused; by company name inside each state
    assert [UUID(row["id"]) for row in rows] == [ok_a, ok_b, failing, leaky, paused]
    by_id = {UUID(row["id"]): row for row in rows}
    assert by_id[ok_b]["status"] == "ok"
    ok = by_id[ok_b]
    assert (ok["jobs"], ok["jobs_today"], ok["last_error"]) == (3, 3, None)
    assert by_id[ok_b]["reader"] == "greenhouse"
    assert by_id[ok_b]["tier"] == "hot"
    assert by_id[ok_b]["company"].startswith("Zeta Ok")
    assert by_id[ok_b]["last_read_at"] is not None
    assert by_id[ok_b]["next_read_at"] is not None
    assert by_id[failing]["status"] == "failing"
    assert by_id[failing]["fail_count"] == 2
    assert by_id[failing]["last_error"] == "the site asked CareerOS to slow down (429)"
    assert by_id[paused]["status"] == "paused"
    assert by_id[paused]["last_error"] == "the site had a problem on its side (503)"
    assert by_id[paused]["next_read_at"] is None  # a paused board is not read again by itself
    assert by_id[leaky]["last_error"] == "the last read failed"


async def test_co_src_04_private_jobs_are_not_counted(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    board_id = await board(ingest_pool, "Private Co", 1)
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "INSERT INTO jobs (board_id, source, source_job_id, url, title, raw_text, raw_json,"
            " content_hash, first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES (%s, 'paste', %s, 'https://example.com/p', 'Private', '', '{}', '\\x00',"
            " now(), now(), %s)",
            (board_id, uuid7().hex, world.meera.workspace_id),
        )
    with signed_in_client("meera@example.com") as client:
        rows = [row for row in client.get(HEALTH).json() if UUID(row["id"]) == board_id]
    assert rows[0]["jobs"] == 1


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ("http_401", "the site refused access (401)"),
        ("http_404", "the site answered 'not found' (404)"),
        ("http_410", "the site says this board is gone (410)"),
        ("http_418", "the site answered with an error (418)"),
        ("http_500", "the site had a problem on its side (500)"),
        ("upstream_timeout", "the site did not answer in time"),
        ("ReadTimeout", "the site did not answer in time"),
        ("ConnectError", "CareerOS could not reach the site"),
        ("BadExtractionError", "the site sent something CareerOS could not read"),
        ("payload_too_large", "the site sent something CareerOS could not read"),
        ("url_not_allowed", "the board's link is not a public web address"),
        (
            "bot_check",
            "the site asks for a browser check before it shows jobs, and CareerOS never gets"
            " around such checks; save its jobs from your browser with the extension",
        ),
        ("http_<b>", "the last read failed"),
        ("ValueError", "the last read failed"),
        (None, None),
    ],
)
def test_co_src_04_plain_reason(code: str | None, words: str | None) -> None:
    assert plain_reason(code) == words


def test_co_src_04_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(HEALTH)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"

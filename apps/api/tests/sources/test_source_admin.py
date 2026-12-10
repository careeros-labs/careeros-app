"""Team tools for job boards and the system health card. Only admins; fictional data only."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.mail import MemoryMailer
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask
from careeros_api.settings import Settings
from careeros_api.sources import repo, service
from careeros_api.sources.schemas import SourceIn, SourceUpdateIn
from tests.conftest import DATA_KEY, World, as_role
from tests.sources.test_source_health import board
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SOURCES = "/api/v1/admin/sources"
HEALTH = "/api/v1/admin/health"
LINA = "lina@example.com"


@pytest.fixture
def lina(admin_db: str, world: World) -> Iterator[TestClient]:
    """Lina, a founder: signed in, then made an admin by the database owner (the only way)."""
    with signed_in_client(LINA) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE users SET role = 'admin' WHERE email = %s", (LINA,))
        yield client


def row_of(admin_db: str, board_id: UUID) -> tuple[object, ...]:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT status, tier, fail_count, backoff_until, next_read_at FROM boards"
            " WHERE id = %s",
            (board_id,),
        ).fetchone()
    assert row is not None
    return tuple(row)


def test_co_adm_03_admin_adds_a_board_by_its_link(lina: TestClient) -> None:
    slug = f"acme{uuid7().hex[-8:]}"
    body = {"url": f"https://jobs.lever.co/{slug}/", "company": f"Acme {slug}", "tier": "hot"}
    first = lina.post(SOURCES, json=body)
    assert first.status_code == 201, first.text
    added = first.json()
    assert (added["reader"], added["url"], added["tier"]) == (
        "lever",
        f"https://jobs.lever.co/{slug}",
        "hot",
    )
    assert (added["status"], added["jobs"], added["last_checked_at"]) == ("ok", 0, None)
    again = lina.post(SOURCES, json={**body, "url": f"https://jobs.lever.co/{slug}"})
    assert (again.status_code, again.json()["id"]) == (200, added["id"])


def test_co_adm_03_a_link_we_cannot_read_is_refused_in_plain_words(lina: TestClient) -> None:
    response = lina.post(SOURCES, json={"url": "https://example.com/careers", "company": "X"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"
    assert "Greenhouse" in response.json()["error"]["message"]


async def test_co_adm_03_pause_resume_and_interval(
    lina: TestClient, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await board(ingest_pool, "Pause Co", jobs=2, fail_count=3, last_error="http_404")
    paused = lina.patch(f"{SOURCES}/{board_id}", json={"status": "paused"})
    assert paused.status_code == 200, paused.text
    assert (paused.json()["status"], paused.json()["jobs"]) == ("paused", 0)  # out of search

    resumed = lina.patch(f"{SOURCES}/{board_id}", json={"status": "active", "tier": "cold"})
    assert (resumed.json()["status"], resumed.json()["tier"]) == ("ok", "cold")
    status, tier, fails, backoff, next_read = row_of(admin_db, board_id)
    assert (status, tier, fails, backoff) == ("active", "cold", 0, None)
    assert isinstance(next_read, datetime)
    assert next_read <= datetime.now(UTC)

    missing = lina.patch(f"{SOURCES}/{uuid7()}", json={"tier": "hot"})
    assert missing.status_code == 404


async def test_co_adm_03_a_faster_interval_brings_the_next_read_closer(
    lina: TestClient, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await board(ingest_pool, "Slow Co")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE boards SET tier = 'cold', next_read_at = now() + interval '7 days'"
            " WHERE id = %s",
            (board_id,),
        )
    assert lina.patch(f"{SOURCES}/{board_id}", json={"tier": "hot"}).status_code == 200
    next_read = row_of(admin_db, board_id)[4]
    assert isinstance(next_read, datetime)
    assert next_read <= datetime.now(UTC) + timedelta(minutes=15)


async def test_co_adm_03_check_now_retries_a_failing_board_once_a_minute(
    lina: TestClient, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await board(ingest_pool, "Retry Co", fail_count=2, last_error="http_404")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE boards SET backoff_until = now() + interval '1 hour',"
            " next_read_at = now() + interval '1 hour' WHERE id = %s",
            (board_id,),
        )
    checked = lina.post(f"{SOURCES}/{board_id}/check")
    assert checked.status_code == 202, checked.text
    status, _, fails, backoff, next_read = row_of(admin_db, board_id)
    assert (status, fails, backoff) == ("active", 2, None)
    assert isinstance(next_read, datetime)
    assert next_read <= datetime.now(UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        assert board_id in await repo.due_boards(conn, 10_000)

    again = lina.post(f"{SOURCES}/{board_id}/check")
    assert again.status_code == 429
    assert int(again.headers["Retry-After"]) > 0


async def test_co_adm_03_check_now_obeys_a_site_that_asked_us_to_wait(
    lina: TestClient, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await board(ingest_pool, "Busy Co", fail_count=1, last_error="http_429")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE boards SET backoff_until = now() + interval '20 minutes' WHERE id = %s",
            (board_id,),
        )
    response = lina.post(f"{SOURCES}/{board_id}/check")
    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= 20 * 60
    assert row_of(admin_db, board_id)[3] is not None  # the wait still stands


async def test_co_adm_03_a_paused_board_must_be_resumed_first(
    lina: TestClient, ingest_pool: AsyncConnectionPool
) -> None:
    board_id = await board(ingest_pool, "Rest Co", fail_count=6, status="paused")
    response = lina.post(f"{SOURCES}/{board_id}/check")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "board_paused"
    assert lina.post(f"{SOURCES}/{uuid7()}/check").status_code == 404


async def test_co_adm_03_system_health_shows_heartbeats_and_the_queue(
    lina: TestClient, queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    async with queue_pool.connection() as conn:
        await queue.beat(conn, "worker")
        await queue.beat(conn, "scheduler")
        await queue.enqueue(conn, NewTask("test.health", uuid7().hex, {}))
        dead = await queue.enqueue(conn, NewTask("test.health", uuid7().hex, {}))
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE tasks SET state = 'dead' WHERE id = %s", (dead,))
    response = lina.get(HEALTH)
    assert response.status_code == 200, response.text
    health = response.json()
    now = datetime.now(UTC)
    for seen in (health["worker_seen_at"], health["scheduler_seen_at"]):
        assert now - datetime.fromisoformat(seen) < timedelta(minutes=1)
    assert health["tasks_waiting"] >= 1
    assert health["tasks_failed"] >= 1
    assert health["oldest_waiting_at"] is not None


async def test_co_src_04_a_read_good_or_bad_is_the_last_check(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    good = await board(ingest_pool, "Good Co")
    bad = await board(ingest_pool, "Bad Co")
    now = datetime.now(UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        await repo.record_ok(conn, good, now, timedelta(hours=8))
        await repo.record_failure(conn, bad, "http_500", timedelta(minutes=5), 6)
    with signed_in_client("ravi@example.com") as client:
        rows = {r["id"]: r for r in client.get("/api/v1/sources/health").json()}
    for board_id in (good, bad):
        assert rows[str(board_id)]["last_checked_at"] is not None


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", SOURCES),
        ("patch", f"{SOURCES}/{uuid7()}"),
        ("post", f"{SOURCES}/{uuid7()}/check"),
        ("get", HEALTH),
    ],
)
def test_co_adm_04_not_an_admin_is_404_and_not_signed_in_is_401(
    world: World, method: str, path: str
) -> None:
    body = {"url": "https://jobs.lever.co/acme", "company": "Acme", "status": "paused"}
    kwargs = {} if method == "get" else {"json": body}
    with signed_in_client("ravi@example.com") as client:
        assert getattr(client, method)(path, **kwargs).status_code == 404
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as anon:
        assert getattr(anon, method)(path, **kwargs).status_code in (401, 403)


async def test_co_adm_04_the_database_refuses_a_non_admin_even_without_the_api(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    board_id = await board(ingest_pool, "Guard Co")
    ravi = world.ravi
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute("SELECT admin_board_set(%s, 'paused', NULL, NULL)", (board_id,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute("UPDATE boards SET status = 'paused' WHERE id = %s", (board_id,))


async def test_co_adm_04_losing_admin_mid_request_is_404_not_500(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    """The route checked the role, then it was taken away: the database refusal reads as 404."""
    board_id = await board(ingest_pool, "Race Co")
    ravi = Principal(world.ravi.user_id, world.ravi.workspace_id, b"x")
    calls = [
        service.add_source(
            app_pool, ravi, SourceIn(url="https://jobs.lever.co/race", company="R", tier="normal")
        ),
        service.update_source(app_pool, ravi, board_id, SourceUpdateIn(status="paused")),
        service.check_source(app_pool, ravi, board_id),
        service.system_health(app_pool, ravi),
    ]
    for call in calls:
        with pytest.raises(NotFoundError):
            await call

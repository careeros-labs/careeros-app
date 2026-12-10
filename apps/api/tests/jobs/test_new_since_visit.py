"""New since your last visit: opening the jobs list moves the visit; jobs first seen after the
visit before this one are new, and stay new while the person looks."""

from datetime import datetime
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

VISIT = "/api/v1/jobs/visit"
SEARCH = "/api/v1/jobs/search"


def fresh_email() -> str:
    return f"visit-{uuid7().hex[-10:]}@example.com"


def me(client: TestClient) -> UUID:
    return UUID(client.get("/api/v1/me").json()["id"])


def set_visits(admin_db: str, user_id: UUID, last: str | None, previous: str | None) -> None:
    """Visit times as SQL intervals before now, such as '2 hours'; None = never."""
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE users SET last_feed_visit_at = now() - %s::interval,"
            " previous_feed_visit_at = now() - %s::interval WHERE id = %s",
            (last, previous, user_id),
        )


def titles(client: TestClient, marker: str, **params: str) -> list[str]:
    items = client.get(SEARCH, params={"q": marker, **params}).json()["items"]
    return [item["title"].split(" zq")[0] for item in items]


async def test_co_srch_09_a_first_visit_has_nothing_new(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.post(VISIT)
        only_new = client.get(SEARCH, params={"since": "last_visit"}).json()
    assert first.status_code == 200, first.text
    assert first.json() == {"since": None, "count": 0}
    assert only_new["items"] == []
    assert only_new["approx_total"] == 0


async def test_co_srch_09_jobs_first_seen_after_the_last_visit_are_new(
    admin_db: str, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE jobs SET first_seen_at = now() - interval '2 days' WHERE title LIKE %s",
            (f"Java Developer {marker}",),
        )
    with signed_in_client(fresh_email()) as client:
        set_visits(admin_db, me(client), "3 hours", None)
        visit = client.post(VISIT).json()
        new = titles(client, marker, since="last_visit")
        everything = titles(client, marker)
        total_new = client.get(SEARCH, params={"since": "last_visit"}).json()["approx_total"]
    since = datetime.fromisoformat(visit["since"])
    assert sorted(new) == ["Data Analyst", "React Engineer"]
    assert sorted(everything) == ["Data Analyst", "Java Developer", "React Engineer"]
    assert visit["count"] == total_new >= 2
    assert since.tzinfo is not None


async def test_co_srch_09_opening_again_within_the_visit_keeps_the_marks(
    admin_db: str, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id = me(client)
        set_visits(admin_db, user_id, "5 hours", "2 days")
        first = client.post(VISIT).json()["since"]
        again = client.post(VISIT).json()["since"]
        # Back 40 minutes later: a new visit, measured from the one before.
        set_visits(admin_db, user_id, "40 minutes", "2 days")
        with psycopg.connect(admin_db) as conn:
            row = conn.execute(
                "SELECT last_feed_visit_at FROM users WHERE id = %s", (user_id,)
            ).fetchone()
        assert row is not None
        later = client.post(VISIT).json()["since"]
    assert first == again
    assert datetime.fromisoformat(later) == row[0]
    assert datetime.fromisoformat(later) > datetime.fromisoformat(first)


async def test_co_srch_09_visit_needs_sign_in(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.headers.pop("X-CSRF-Token")
        assert client.post(VISIT).status_code == 403
        client.cookies.clear()
        assert client.post(VISIT).status_code == 401
        assert client.get(SEARCH, params={"since": "last_visit"}).status_code == 401


async def test_co_srch_09_one_persons_visit_never_moves_anothers(
    admin_db: str, world: World
) -> None:
    with signed_in_client(fresh_email()) as lina, signed_in_client(fresh_email()) as sam:
        lina_id, sam_id = me(lina), me(sam)
        set_visits(admin_db, lina_id, "5 hours", None)
        set_visits(admin_db, sam_id, "5 hours", None)
        lina.post(VISIT)
        with psycopg.connect(admin_db) as conn:
            rows = conn.execute(
                "SELECT id, previous_feed_visit_at IS NOT NULL FROM users WHERE id = ANY(%s)",
                ([lina_id, sam_id],),
            ).fetchall()
    assert dict(rows) == {lina_id: True, sam_id: False}

"""Every job card says when CareerOS last saw the posting open, so "checked 3h ago" is a fact,
not a guess. Made-up jobs."""

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


async def test_f3_cards_and_the_job_page_say_when_the_job_was_last_checked(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE jobs SET last_seen_at = '2026-12-10T09:00:00Z' WHERE title LIKE %s",
            (f"%{marker}",),
        )
    with signed_in_client("ravi@example.com") as client:
        items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        detail = client.get(f"/api/v1/jobs/{items[0]['id']}").json()
    assert {i["last_checked_at"] for i in items} == {"2026-12-10T09:00:00Z"}
    assert detail["last_checked_at"] == "2026-12-10T09:00:00Z"

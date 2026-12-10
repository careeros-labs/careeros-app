"""CO-RTR-03: a vendor or staffing posting that names no end client says so, so the person asks
before any RTR. The client is read by code from the posting's own words. Fictional data.
"""

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


async def posted(ingest_pool: AsyncConnectionPool, admin_db: str, text: str, kind: str) -> str:
    """A public job with this text, posted by this kind of company."""
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE title = %s", (f"Java Developer {marker}",)
        ).fetchone()
        assert row is not None
        conn.execute("UPDATE jobs SET raw_text = %s WHERE id = %s", (text, row[0]))
        poster = {"value": kind, "quote": None, "source": "rules", "confidence": 0.9}
        conn.execute(
            "UPDATE job_facts SET facts = facts || %s WHERE job_id = %s",
            (Jsonb({"poster_kind": poster}), row[0]),
        )
    return str(row[0])


async def test_co_rtr_03_a_staffing_post_without_a_client_says_so(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    unnamed = await posted(
        ingest_pool, admin_db, "Java role for our client in Dallas.", "staffing_agency"
    )
    named = await posted(
        ingest_pool, admin_db, "Java role. End client: Example Bank. Dallas.", "staffing_agency"
    )
    direct = await posted(ingest_pool, admin_db, "Join our Java team in Dallas.", "employer")
    with signed_in_client("ravi@example.com") as client:
        cards = {i: client.get(f"/api/v1/jobs/{i}").json() for i in (unnamed, named, direct)}
    assert cards[unnamed]["end_client_unknown"] is True
    assert cards[named]["end_client_unknown"] is False
    assert cards[named]["end_client"]["value"] == "Example Bank"
    assert cards[named]["end_client"]["quote"] == "End client: Example Bank"
    assert cards[direct]["end_client_unknown"] is False  # the employer is its own client

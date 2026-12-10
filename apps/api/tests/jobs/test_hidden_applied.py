"""When "Hide jobs I applied to" is on, the list says how many it hid, so they can be shown
again. Made-up jobs."""

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio


async def test_f3_hiding_applied_jobs_says_how_many_were_hidden(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        first, second, _ = job_ids(client, marker)
        for job in (first, second):
            app = client.post("/api/v1/applications", json={"job_id": job}).json()
            move(client, app, "applied")
        hidden = client.get(
            "/api/v1/jobs/search", params={"q": marker, "hide_applied": "true"}
        ).json()
        shown = client.get("/api/v1/jobs/search", params={"q": marker}).json()
    assert (hidden["approx_total"], hidden["hidden_applied"]) == (1, 2)
    assert shown["hidden_applied"] is None  # nothing was hidden, so nothing is counted

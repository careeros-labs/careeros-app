"""An application row shows the deal: pay, tax terms, vendor and end client, as the job says."""

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

VENDOR_POST = "We are an IT staffing firm hiring for our client. C2C or W2."
# The rules do not read an end client yet; the AI reading would store it like this.
END_CLIENT = {"value": "Example Bank", "quote": "for our client, Example Bank", "source": "ai"}


async def test_f3_application_job_has_the_same_deal_facts_as_the_job(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool, java_text=VENDOR_POST)
    with signed_in_client("ravi@example.com") as client:
        cards = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        java = next(c for c in cards if c["title"].startswith("Java"))
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE job_facts SET facts = jsonb_set(facts, '{end_client}', %s)"
                " WHERE job_id = %s",
                (Jsonb(END_CLIENT), java["id"]),
            )
        detail = client.get(f"/api/v1/jobs/{java['id']}").json()
        saved = client.post("/api/v1/applications", json={"job_id": java["id"]}).json()
        listed = client.get("/api/v1/applications").json()["items"]
    # The seed must really be a vendor post with an end client, or this test proves nothing.
    assert java["company"]["kind"] == "staffing_agency"
    assert detail["end_client"]["value"] == "Example Bank"
    for job in (saved["job"], next(a for a in listed if a["id"] == saved["id"])["job"]):
        assert job["pay"] == java["pay"]
        assert job["tax_terms"] == ["c2c", "w2"] == java["tax_terms"]["value"]
        assert job["vendor_name"] == java["company"]["name"]
        assert job["end_client"] == "Example Bank"


async def test_f3_a_job_that_states_nothing_gives_empty_deal_facts(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        cards = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        analyst = next(c for c in cards if c["title"].startswith("Data Analyst"))
        job = client.post("/api/v1/applications", json={"job_id": analyst["id"]}).json()["job"]
    assert (job["pay"], job["tax_terms"], job["vendor_name"], job["end_client"]) == (
        None,
        [],
        None,
        None,
    )

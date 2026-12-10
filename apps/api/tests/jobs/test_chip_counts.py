"""CO-SRCH-02 live counts: for each on/off chip, how many jobs the current search would list with
that chip turned on too, counted up to the same 1,000 cap as approx_total. Fictional jobs."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import post_jobs
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
CHIPS = "/api/v1/jobs/search/chips"


def counts(client: TestClient, marker: str, **on: Any) -> dict[str, int]:
    response = client.get(CHIPS, params={"q": marker, **on})
    assert response.status_code == 200, response.text
    body = response.json()
    assert {c["at_least"] for c in body["chips"]} == {False}  # far under the 1,000 cap
    assert body["note"] == "Each count stops at 1,000: then it means 1,000 or more."
    return {c["chip"]: c["count"] for c in body["chips"]}


async def test_co_srch_02_each_chip_counts_the_jobs_it_would_leave(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    texts = {
        "sponsor": "Visa sponsorship available.",
        "citizens": "US citizens only.",
        "agency": "We are a staffing agency hiring for a client.",
        "pool": "Join our talent pool.",
        "grad": "Recent graduates are welcome to apply.",
        "opt": "OPT and CPT candidates are welcome. Recent graduates are welcome too.",
        "charity": "We are a 501(c)(3) nonprofit organization.",
    }
    await post_jobs(ingest_pool, marker, "Example Bank", texts)
    with signed_in_client(fresh_email()) as client:
        alone = counts(client, marker)
        with_grad = counts(client, marker, new_grad=True)
        listed = client.get("/api/v1/jobs/search", params={"q": marker, "new_grad": True}).json()
        client.cookies.clear()
        assert client.get(CHIPS, params={"q": marker}).status_code == 401
    assert alone == {
        "sponsors_visa": 1,
        "no_citizenship_required": 6,
        "hide_staffing": 6,
        "hide_ghost": 6,
        "hide_applied": 7,
        "new_grad": 2,
        "opt_cpt_ok": 1,
        "nonprofit": 1,
    }
    # Chips combine: with New grad on, each count is of the 2 new-grad jobs.
    assert (with_grad["opt_cpt_ok"], with_grad["nonprofit"], with_grad["new_grad"]) == (1, 0, 2)
    assert with_grad["new_grad"] == listed["approx_total"]  # the same count the list gives

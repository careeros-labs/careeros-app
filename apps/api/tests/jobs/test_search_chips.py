"""CO-SRCH-02/05 with CO-LEGAL-02: one-click chips on the JOB's own terms (never on who the person
is) and a saved exclude list per person. Fictional companies and jobs."""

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
SEARCH = "/api/v1/jobs/search"
EXCLUDES = "/api/v1/search-excludes"


def names(client: TestClient, marker: str, **chips: Any) -> list[str]:
    items = client.get(SEARCH, params={"q": marker, "limit": 50, **chips}).json()["items"]
    return sorted(item["title"].split()[-1] for item in items)


async def jobs(ingest_pool: AsyncConnectionPool) -> str:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {
            "sponsor": "Visa sponsorship available.",
            "citizens": "US citizens only.",
            "greencard": "US citizens or green card holders only.",
            "person": "US persons only.",
            "agency": "We are a staffing agency hiring for a client.",
            "pool": "Join our talent pool.",
            "plain": "C2C only.",
        },
    )
    await post_jobs(ingest_pool, marker, "Lina Labs", {"lina": "C2C only."})
    return marker


async def test_co_srch_02_chips_filter_on_the_jobs_own_terms(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        every = names(client, marker)
        sponsors = names(client, marker, sponsors_visa=True)
        no_citizenship = names(client, marker, no_citizenship_required=True)
        no_agency = names(client, marker, hide_staffing=True)
        no_ghost = names(client, marker, hide_ghost=True)
        both = names(client, marker, hide_staffing=True, hide_ghost=True)
    assert every == [
        "agency",
        "citizens",
        "greencard",
        "lina",
        "person",
        "plain",
        "pool",
        "sponsor",
    ]
    assert sponsors == ["sponsor"]
    # Only "citizens only" is hidden: a green card holder or US person may take the other two.
    assert "citizens" not in no_citizenship
    assert {"greencard", "person", "plain"} <= set(no_citizenship)
    assert "agency" not in no_agency
    assert "pool" not in no_ghost
    assert both == ["citizens", "greencard", "lina", "person", "plain", "sponsor"]


async def test_co_srch_02_new_grad_opt_and_nonprofit_chips_read_the_posting(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    texts = {
        "grad": "Recent graduates are welcome to apply.",
        "senior": "This is not a new grad role.",
        "opt": "OPT and CPT candidates are welcome.",
        "noopt": "USC/GC only, no H1B, OPT or CPT.",
        "charity": "We are a 501(c)(3) nonprofit organization.",
        "plain": "C2C only.",
    }
    await post_jobs(ingest_pool, marker, "Example Bank", texts)
    with signed_in_client(fresh_email()) as client:
        grads = names(client, marker, new_grad=True)
        opt = names(client, marker, opt_cpt_ok=True)
        charity = names(client, marker, nonprofit=True)
        all_three = names(client, marker, new_grad=True, opt_cpt_ok=True)
    assert (grads, opt, charity, all_three) == (["grad"], ["opt"], ["charity"], [])


async def test_co_srch_05_hide_jobs_already_applied_to_but_not_only_saved(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        ids = {
            i["title"].split()[-1]: i["id"]
            for i in client.get(SEARCH, params={"q": marker, "limit": 50}).json()["items"]
        }
        client.post("/api/v1/applications", json={"job_id": ids["sponsor"]})
        applied = client.post("/api/v1/applications", json={"job_id": ids["plain"]}).json()
        client.patch(
            f"/api/v1/applications/{applied['id']}",
            json={"stage": "applied"},
            headers={"If-Match": f'"{applied["version"]}"'},
        )
        hidden = names(client, marker, hide_applied=True)
    assert "plain" not in hidden
    assert "sponsor" in hidden  # only saved, not applied


async def test_co_srch_05_a_saved_exclude_list_hides_companies_and_words(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        company = client.post(EXCLUDES, json={"kind": "company", "value": "lina labs"})
        again = client.post(EXCLUDES, json={"kind": "company", "value": "Lina Labs"})
        word = client.post(EXCLUDES, json={"kind": "keyword", "value": "talent"})
        bad = client.post(EXCLUDES, json={"kind": "person", "value": "x"})
        listed = client.get(EXCLUDES).json()["items"]
        hidden = names(client, marker)
        with signed_in_client(fresh_email()) as other:
            theirs = names(other, marker)
            gone_for_them = other.delete(f"{EXCLUDES}/{company.json()['id']}")
        client.delete(f"{EXCLUDES}/{company.json()['id']}")
        back = names(client, marker)
    assert (company.status_code, again.status_code, word.status_code) == (201, 200, 201)
    assert bad.status_code == 422
    assert [(e["kind"], e["value"]) for e in listed] == [
        ("company", "lina labs"),
        ("keyword", "talent"),
    ]
    assert hidden == ["agency", "citizens", "greencard", "person", "plain", "sponsor"]
    assert "lina" in theirs  # one person's list never hides jobs for another
    assert gone_for_them.status_code == 404
    assert "lina" in back

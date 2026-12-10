"""What-if: more strong matches if one saved preference were looser; read only, never saved."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.today.test_today import EXCELLENT, fresh_email, post_jobs, wants_zebra_jobs

pytestmark = pytest.mark.anyio

URL = "/api/v1/insights/what-if"


async def test_j4_counts_the_extra_strong_matches_each_looser_preference_would_bring(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    senior = "Senior Zebra Keeper"
    await post_jobs(
        ingest_pool,
        marker,
        {
            "best": ({**EXCELLENT, "title": senior}, 1),
            "hybrid": ({**EXCELLENT, "title": senior, "workplace": "hybrid"}, 30),
            "fulltime": ({**EXCELLENT, "title": senior, "employment": "Full Time"}, 50),
            "w2": ({**EXCELLENT, "title": senior, "text": "W2 only."}, 70),
            "both": (
                {
                    "title": senior,
                    "text": "W2 only.",
                    "employment": "Contract",
                    "workplace": "hybrid",
                },
                90,
            ),
            "old": ({**EXCELLENT, "title": senior, "workplace": "hybrid"}, 24 * 8),
        },
    )
    with signed_in_client(fresh_email()) as client:
        # A known work status, so a job one preference away is strong under fit-4.
        wants_zebra_jobs(client, marker, work_status="citizen", work_status_consent=True)
        prefs_before = client.get("/api/v1/profiles").json()
        fits = {
            item["title"].split()[-1]: item["fit"]
            for item in client.get("/api/v1/jobs/search", params={"q": marker, "limit": 50}).json()[
                "items"
            ]
        }
        body = client.get(URL)
        prefs_after = client.get("/api/v1/profiles").json()
    assert body.status_code == 200, body.text
    assert prefs_after == prefs_before  # nothing was saved
    # One hard conflict each (workplace, job type, tax term) caps hybrid, fulltime and w2 at Low;
    # "both" has two, so no single looser preference lifts it.
    labels = {name: fits[name]["label"] for name in ("hybrid", "fulltime", "w2", "both")}
    assert labels == {"hybrid": "low", "fulltime": "low", "w2": "low", "both": "low"}
    answer = body.json()
    # Only best is strong already; "old" is 8 days old, outside the week.
    assert (answer["days"], answer["matches"]) == (7, 1)
    more = {c["key"]: c["more"] for c in answer["changes"]}
    assert more == {"hybrid": 1, "any_job_type": 1, "any_tax_term": 1, "any_level": 0}
    examples = {c["key"]: c["examples"] for c in answer["changes"]}
    assert [t.split()[-1] for t in examples["any_job_type"]] == ["fulltime"]
    assert [t.split()[-1] for t in examples["any_tax_term"]] == ["w2"]
    assert [t.split()[-1] for t in examples["hybrid"]] == ["hybrid"]


def test_j4_no_profile_means_no_matches_and_no_changes(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL)
    assert body.status_code == 200
    assert body.json() == {"days": 7, "matches": 0, "changes": []}


def test_j4_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(URL)
    assert response.status_code == 401


def test_j4_changes_loosen_only_what_was_set_and_lower_pay_by_10_percent() -> None:
    from careeros_api.insights import whatif

    prefs = {
        "workplace": "remote_preferred",
        "employment_types": ["contract"],
        "tax_terms": [],
        "rate_floors": [{"tax_term": "c2c", "amount": "65", "currency": "USD", "period": "hour"}],
    }
    found = whatif.changes(prefs)
    assert [key for key, _, _ in found] == ["any_job_type", "lower_pay"]
    floor = {"tax_term": "c2c", "amount": "65", "currency": "USD", "period": "hour"}
    lowered = {"rate_floors": [dict(floor)]}
    found[1][2](lowered)
    assert lowered["rate_floors"][0]["amount"] == "58.50"
    assert floor["amount"] == "65"

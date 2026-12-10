"""Skill return: how many more of the last 60 days' jobs would be strong matches with a proven
story for one skill, and what those jobs state as pay. Read only: it scores a copy."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.platform.test_shared_workspace import team  # noqa: F401 (a fixture)
from tests.support.client import signed_in_client
from tests.today.test_today import EXCELLENT, fresh_email, post_jobs

pytestmark = pytest.mark.anyio

URL = "/api/v1/insights/skill-return"
STORY = {"action": "Moved the nightly reports to Databricks jobs.", "skills": ["Databricks"]}


def wants(client: TestClient, marker: str, **more: Any) -> None:
    """Contract C2C remote jobs titled with the marker; COBOL is the only skill listed."""
    profile = client.post("/api/v1/profiles", json={"name": "Data"}).json()
    prefs = {
        "titles": [marker],  # only this test's jobs share the marker
        "skills": ["COBOL"],
        "employment_types": ["contract"],
        "tax_terms": ["c2c"],
        "workplace": "remote_only",
        **more,
    }
    saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
    assert saved.status_code == 200, saved.text


def job(text: str = "") -> dict[str, str]:
    return {**EXCELLENT, "text": f"C2C only. {text}"}


async def test_counts_the_extra_strong_matches_a_proven_skill_would_bring(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        {
            "rated": (job("Databricks pipelines. Rate: $85/hr."), 2),
            "unrated": (job("Databricks and Spark."), 30),
            "plain": (job("Spark only."), 40),
            "cobol": (job("COBOL and Databricks."), 50),
            "old": (job("Databricks."), 24 * 61),
        },
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        before = (client.get("/api/v1/profiles").json(), client.get("/api/v1/evidence").json())
        body = client.get(URL, params={"skill": "databricks"})
        after = (client.get("/api/v1/profiles").json(), client.get("/api/v1/evidence").json())
    assert body.status_code == 200, body.text
    assert after == before  # nothing saved, no story made
    answer = body.json()
    # "cobol" is strong already; "plain" does not name Databricks; "old" is 61 days old.
    assert answer["skill"] == "Databricks"
    assert (answer["days"], answer["already_proven"], answer["more"]) == (60, False, 2)
    assert [t.split()[-1] for t in answer["examples"]] == ["rated", "unrated"]
    # One stated rate is far too few for a typical rate: counts only.
    assert (answer["with_pay"], answer["hourly"]) == (1, 1)
    # Other tests' fresh jobs fill the rest of the list, so only the rule is checked here.
    assert answer["capped"] == (answer["looked_at"] == 200)
    c2c = {"tax_term": "c2c", "hourly": 1, "median_hourly": None, "your_floor": None}
    assert (answer["by_term"], answer["unstated"]) == ([c2c], 0)


async def test_rates_are_counted_per_tax_term_with_a_median_only_from_30(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"

    def rated(terms: str, rate: int) -> dict[str, str]:
        return {**EXCELLENT, "text": f"{terms} Databricks. Rate: ${rate}/hr."}

    jobs = {f"c{i}": (rated("C2C only.", 81 + i % 9), 1.0 + i) for i in range(31)}
    jobs |= {f"w{i}": (rated("W2 only.", 81 + i), 40.0 + i) for i in range(3)}
    jobs["both"] = (rated("C2C or W2.", 85), 50.0)
    jobs["unsaid"] = (rated("", 80), 51.0)
    jobs["yearly"] = (job("Databricks. Salary: $150,000 per year."), 52.0)
    await post_jobs(ingest_pool, marker, jobs)
    # Floors just above every rate (pay "near your floor"), so pay alone never makes a job strong.
    c2c = {"tax_term": "c2c", "amount": "90", "currency": "USD", "period": "hour"}
    w2 = {"tax_term": "w2", "amount": "89", "currency": "USD", "period": "hour"}
    with signed_in_client(fresh_email()) as client:
        wants(client, marker, tax_terms=["c2c", "w2"], rate_floors=[c2c, w2])
        answer = client.get(URL, params={"skill": "Databricks"}).json()
    assert (answer["more"], answer["with_pay"], answer["hourly"]) == (37, 37, 36)
    # "both" counts in C2C and in W2; "unsaid" states no tax term, so it has no median anywhere.
    assert answer["by_term"] == [
        {
            "tax_term": "c2c",
            "hourly": 32,
            "median_hourly": {"amount": "84.50", "currency": "USD", "period": "hour"},
            "your_floor": c2c,
        },
        {"tax_term": "w2", "hourly": 4, "median_hourly": None, "your_floor": w2},
    ]
    assert answer["unstated"] == 1


async def test_a_skill_already_proven_adds_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"rated": (job("Databricks."), 2)})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        cobol = client.get(URL, params={"skill": "cobol"}).json()
        assert client.post("/api/v1/evidence", json=STORY).status_code == 201
        answer = client.get(URL, params={"skill": "Databricks"}).json()
    assert (answer["already_proven"], answer["more"], answer["examples"]) == (True, 0, [])
    # Listed but with no story: not proven, and the answer says these jobs already count it.
    assert (cobol["skill"], cobol["listed"], cobol["already_proven"]) == ("COBOL", True, False)


def test_a_skill_outside_the_dictionary_is_refused(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        unknown = client.get(URL, params={"skill": "Basket weaving"})
        missing = client.get(URL)
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (422, "validation_failed")
    assert missing.status_code == 422


async def test_a_teammates_profile_and_stories_are_never_used(
    ingest_pool: AsyncConnectionPool,
    world: World,
    team: tuple[str, str],  # noqa: F811
) -> None:
    asha, sam = team
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"rated": (job("Databricks."), 2)})
    with signed_in_client(asha) as client:
        wants(client, marker)
        assert client.post("/api/v1/evidence", json=STORY).status_code == 201
        ashas = client.get(URL, params={"skill": "Databricks"}).json()
    with signed_in_client(sam) as client:
        sams = client.get(URL, params={"skill": "Databricks"}).json()
    assert ashas["already_proven"]
    assert ashas["looked_at"] > 0
    # Sam has no profile and no story of his own: nothing is scored and nothing is proven.
    assert (sams["already_proven"], sams["more"], sams["looked_at"]) == (False, 0, 0)


def test_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(URL, params={"skill": "Databricks"})
    assert response.status_code == 401

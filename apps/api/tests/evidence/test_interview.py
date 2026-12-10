"""CO-EVD-04: a short guided interview per skill (at most 3 required questions + 2 optional),
asked only for skills the person's matching jobs need and that are not yet proven. The answers
become a DRAFT the person confirms. Text only; no AI."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import EXCELLENT, fresh_email, post_jobs

pytestmark = pytest.mark.anyio

URL = "/api/v1/evidence/interview"


def wants(client, marker: str, skills: list[str]) -> None:  # type: ignore[no-untyped-def]
    profile = client.post("/api/v1/profiles", json={"name": "Main"}).json()
    prefs = {
        "titles": [f"{marker} Keeper"],
        "skills": skills,
        "employment_types": ["contract"],
        "tax_terms": ["c2c"],
        "workplace": "remote_only",
    }
    assert (
        client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs).status_code == 200
    )


async def test_co_evd_04_asks_about_needed_skills_that_are_not_proven(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    jobs: dict[str, tuple[dict[str, str], float]] = {
        f"j{i}": (
            {
                **EXCELLENT,
                "title": "Senior Zebra Keeper",
                "text": f"C2C only. {marker} Kafka Spark.",
            },
            i + 1,
        )
        for i in range(3)
    }
    jobs["j9"] = (
        {**EXCELLENT, "title": "Senior Zebra Keeper", "text": f"C2C only. {marker} Kafka."},
        5,
    )
    await post_jobs(ingest_pool, marker, jobs)
    with signed_in_client(fresh_email()) as client:
        wants(client, marker, [marker, "Kafka", "Spark", "Cobol"])
        client.post(
            "/api/v1/evidence", json={"action": f"Built {marker} things.", "skills": [marker]}
        )
        body = client.get(URL).json()
    asked = [(s["skill"], s["jobs"], s["level"]) for s in body["skills"]]
    # The marker skill is proven by a confirmed story; Cobol no matching job needs.
    assert asked == [("Kafka", 4, "mentioned"), ("Spark", 3, "mentioned")]
    required = [q["key"] for q in body["questions"] if q["required"]]
    optional = [q["key"] for q in body["questions"] if not q["required"]]
    assert (required, optional) == (
        ["built", "tools_how", "result"],
        ["collaboration", "challenge"],
    )


def test_co_evd_04_answers_become_a_draft_that_proves_nothing_yet(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(
            URL,
            json={
                "skill": "Kafka",
                "built": "Moved order events to Kafka topics.",
                "tools_how": "Kafka Connect for the database feed.",
                "result": "Orders show up in 2 seconds instead of 5 minutes.",
            },
        )
        missing = client.post(URL, json={"skill": "Kafka", "built": "x", "tools_how": "y"})
        body = client.get("/api/v1/evidence").json()
    assert made.status_code == 201, made.text
    item = made.json()
    assert (item["origin"], item["from_interview"], item["verified"]) == ("typed", True, False)
    assert item["built"] == "Moved order events to Kafka topics."
    assert item["tools"] == [{"tool": "Kafka", "how_used": "Kafka Connect for the database feed."}]
    assert item["skills"] == ["Kafka"]
    assert missing.status_code == 422
    assert body["drafts"] == 1
    assert {p["skill"]: p["level"] for p in body["proof"]}["Kafka"] == "mentioned"

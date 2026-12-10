"""G3: the prep plan cut to the time the person has, filled from their own records: the job's
skills with their proof, case studies to say out loud, and their notes. Rules only, no AI.
Fictional people and jobs."""

from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.prep import plan
from tests.conftest import World
from tests.evidence.test_interview import wants
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio

NEXT_WEEK = datetime.now(UTC) + timedelta(days=7)


def test_g3_a_day_plan_adds_up_and_names_the_unproven_skills() -> None:
    steps, _ = plan(480, "client_technical", ["Python", "Airflow"])
    assert sum(step.minutes for step in steps) == 480
    gaps = [s for s in steps if "Python, Airflow" in s.step]
    assert len(gaps) == 1
    assert "honestly" in gaps[0].detail


async def test_g3_prep_uses_the_jobs_skills_stories_and_notes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot and Kafka. Python a plus. C2C.")
    with signed_in_client(fresh_email()) as client:
        wants(client, marker, ["Kafka", "Python", "Cobol"])
        story = client.post(
            "/api/v1/evidence", json={"action": "Built Kafka consumers.", "skills": ["Kafka"]}
        ).json()
        client.post(
            "/api/v1/case-studies", json={"title": "Faster events", "evidence_ids": [story["id"]]}
        )
        java = next(a for a in applications(client, marker) if "Java" in a["job"]["title"])
        client.post(
            f"/api/v1/applications/{java['id']}/events",
            json={"type": "note", "note": "Recruiter said the team uses Kafka a lot."},
        )
        made = add(client, java["id"], starts_at=at(NEXT_WEEK), ends_at=None)
        url = f"/api/v1/rounds/{made['id']}/prep"
        short = client.get(url, params={"minutes": 10}).json()
        half = client.get(url, params={"minutes": 30}).json()
        day = client.get(url, params={"minutes": 480}).json()
    assert [(s["skill"], s["level"]) for s in short["skills"]] == [
        ("Python", "mentioned"),
        ("Kafka", "proven"),
    ]
    assert [(s["title"], s["skills"]) for s in short["stories"]] == [("Faster events", ["Kafka"])]
    assert (short["say_for"], half["say_for"], day["say_for"]) == ("short", "medium", "long")
    assert short["notes"] == [
        "Ask about the client and the rate.",
        "Recruiter said the team uses Kafka a lot.",
    ]
    assert any("Python" in step["step"] for step in half["steps"])
    assert sum(step["minutes"] for step in day["steps"]) == 480


async def test_g3_prep_without_records_is_the_plain_plan(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], starts_at=at(NEXT_WEEK), ends_at=None, notes=None)
        body = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 30}).json()
    assert (body["skills"], body["stories"], body["notes"]) == ([], [], [])
    assert [s["step"] for s in body["steps"]][2] == "Read the job post once more"

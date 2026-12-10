"""CO-PARSE-05: tools on a confirmed resume entry's "Environment:" line count as MENTIONED (never
proven) in a job's rubric, with the line they came from. Fit does not change. Fictional data."""

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import ProofLevel
from careeros_api.roles.rubric import resume_tools, with_resume_tools
from careeros_api.roles.schemas import JobPriority
from tests.conftest import World
from tests.matching.fit_accuracy import RESULT_FILE, measure

pytestmark = pytest.mark.anyio


def priority(name: str, proof: ProofLevel | None = "none", stories: int = 0) -> JobPriority:
    return JobPriority(
        kind="skill", name=name, need="must", quote=name, why=None, proof=proof, stories=stories
    )


def test_co_parse_05_only_known_tools_from_confirmed_entries_count() -> None:
    entries = [
        {"line": 6, "environment_tools": ["Spring Boot", "Postgres", "fast-paced", "hybrid"]},
        {"line": 12, "environment_tools": ["collaborative team", "remote", "Kafka"]},
    ]
    tools = resume_tools(entries)
    assert set(tools) == {"spring boot", "postgresql", "kafka"}
    assert tools["postgresql"] == 6
    assert tools["kafka"] == 12


def test_co_parse_05_mentioned_on_the_resume_with_its_line_never_proven() -> None:
    tools = {"kafka": 12, "postgresql": 6}
    found = with_resume_tools(
        [
            priority("Kafka"),  # none -> mentioned, with the line
            priority("PostgreSQL", proof="mentioned"),  # already mentioned: gains the line
            priority("Python", proof="proven", stories=2),  # proven stays proven, no note
            priority("Rust"),  # not on the resume: unchanged
        ],
        tools,
    )
    assert [(p.name, p.proof, p.proof_note) for p in found] == [
        ("Kafka", "mentioned", "mentioned on your resume (line 12)"),
        ("PostgreSQL", "mentioned", "mentioned on your resume (line 6)"),
        ("Python", "proven", None),
        ("Rust", "none", None),
    ]


def test_co_parse_05_fit_numbers_are_identical() -> None:
    """Fit reads preference skills against the posting, never the resume's tools."""
    import json

    kept = json.loads(RESULT_FILE.read_text())
    now = measure()
    assert (now["agreed"], now["traps_above_low"]) == (kept["agreed"], kept["traps_above_low"])


async def test_co_parse_05_a_jobs_rubric_shows_the_resume_line(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    from uuid import uuid7

    import psycopg

    from tests.profile.test_engagement_confirm import confirm, upload
    from tests.support.client import signed_in_client
    from tests.support.jobs import seed

    marker = await seed(ingest_pool, java_text="You must have Kafka streaming experience.")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT id FROM jobs WHERE title = %s", (f"Java Developer {marker}",)
        ).fetchone()
    assert row is not None
    with signed_in_client(f"ravi.{uuid7().hex[-8:]}@example.com") as client:
        before = client.get(f"/api/v1/jobs/{row[0]}/rubric").json()
        resume_id = upload(client)
        mine = {"employer_of_record": "Ravi Tech LLC", "environment_tools": ["Kafka", "hybrid"]}
        assert confirm(client, resume_id, 4, mine).status_code == 200
        after = client.get(f"/api/v1/jobs/{row[0]}/rubric").json()
    kafka = [p for p in after["priorities"] if p["name"].casefold() == "kafka"]
    assert [(p["proof"], p["proof_note"]) for p in kafka] == [
        ("mentioned", "mentioned on your resume (line 4)")
    ]
    assert all(p["proof_note"] is None for p in before["priorities"])


def test_co_parse_05_a_related_tool_is_not_the_same_skill() -> None:
    entries = [{"line": 3, "environment_tools": ["React Native"]}]
    assert "react" not in resume_tools(entries)

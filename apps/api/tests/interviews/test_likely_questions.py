"""CO-INT-01: likely questions per job, from the job's named skills and the person's own debriefs
at the same company. Rules only; nothing invented. Fictional people and jobs."""

from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.prep import likely_questions
from careeros_api.interviews.schemas import AskedBefore, PrepSkill
from tests.conftest import World
from tests.evidence.test_interview import wants
from tests.interviews.test_asked_before import debrief
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
NOW = datetime.now(UTC)


def skill(name: str) -> PrepSkill:
    return PrepSkill(skill=name, level="proven")


def asked(text: str, days: int = 20) -> AskedBefore:
    return AskedBefore(
        question=text,
        asked_at=datetime(2026, 11, 20, 15, tzinfo=UTC) - timedelta(days=days - 20),
        round_type="client_technical",
        job_title="Java Developer",
    )


def test_co_int_01_a_skill_the_posting_asks_for_gives_a_question_with_its_reason() -> None:
    found = likely_questions([skill("Kafka")], [])
    assert [(q.source, q.reason) for q in found] == [
        ("posting", "Because the posting asks for Kafka.")
    ]
    assert "Kafka" in found[0].text


def test_co_int_01_your_own_log_gives_the_question_with_its_date() -> None:
    found = likely_questions([], [asked("How do you size Kafka partitions?")])
    assert found[0].text == "How do you size Kafka partitions?"
    assert found[0].source == "your_log"
    assert found[0].reason == "Asked at an earlier round there, on Nov 20, 2026."


def test_co_int_01_at_most_eight_and_skills_come_first() -> None:
    skills = [skill(f"Skill{i}") for i in range(7)]
    log = [asked(f"Question {i}?") for i in range(6)]
    found = likely_questions(skills, log)
    assert len(found) == 8
    assert [q.source for q in found] == ["posting"] * 5 + ["your_log"] * 3


def test_co_int_01_the_same_logged_question_shows_once() -> None:
    found = likely_questions([], [asked("Tell me about a bug."), asked("tell me about a bug.")])
    assert len(found) == 1


async def test_co_int_01_prep_answer_holds_skill_and_log_questions(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot and Kafka. C2C.")
    with signed_in_client(fresh_email()) as client:
        wants(client, marker, ["Kafka"])
        first, second, _ = applications(client, marker)
        past = add(client, first["id"], starts_at=at(NOW - timedelta(days=5)), ends_at=None)
        debrief(client, past["id"], "How do you size Kafka partitions?")
        coming = add(client, second["id"], starts_at=at(NOW + timedelta(days=7)), ends_at=None)
        prep = client.get(f"/api/v1/rounds/{coming['id']}/prep", params={"minutes": 30}).json()
    sources = [q["source"] for q in prep["likely_questions"]]
    assert sources[-1] == "your_log"
    assert prep["likely_questions"][-1]["text"] == "How do you size Kafka partitions?"


async def test_co_int_01_another_persons_log_never_gives_a_question(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as one:
        past = add(
            one,
            applications(one, marker)[0]["id"],
            starts_at=at(NOW - timedelta(days=4)),
            ends_at=None,
        )
        debrief(one, past["id"], "Private question")
    with signed_in_client(fresh_email()) as two:
        coming = add(
            two,
            applications(two, marker)[0]["id"],
            starts_at=at(NOW + timedelta(days=7)),
            ends_at=None,
        )
        prep = two.get(f"/api/v1/rounds/{coming['id']}/prep", params={"minutes": 30}).json()
    assert all(q["text"] != "Private question" for q in prep["likely_questions"])

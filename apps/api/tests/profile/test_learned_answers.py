"""Learning answers from typing (CO-PROF-10): the filler asks "Save this answer?" once; the answer
is reused only on the exact same normalised question (lower case, no punctuation, the company as
{company}); a reused answer that names another company or a past date carries a warning. Legal
questions are never learned this way (H2). Suggesting never saves. Fictional people and jobs."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import post_jobs
from tests.conftest import World
from tests.profile.test_answers import MATCH, answers_url, question
from tests.profile.test_contact import new_profile, person
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
SUGGEST = "/api/v1/answers/suggest"


async def a_job(client: TestClient, ingest_pool: AsyncConnectionPool) -> tuple[str, str]:
    """(job id, its company name) for a fresh company."""
    marker = await seed(ingest_pool)
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    return job["id"], job["company"]["name"]


def suggest(client: TestClient, text: str, job_id: str | None = None) -> dict[str, Any]:
    answer = client.post(SUGGEST, json={"question": question(text), "job_id": job_id})
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


async def test_co_prof_10_a_saved_answer_comes_back_only_on_the_same_question(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        first, first_company = await a_job(client, ingest_pool)
        other, other_company = await a_job(client, ingest_pool)
        typed = f"Why do you want to work at {first_company}?"
        offer = suggest(client, typed, first)
        answers_before = client.get(answers_url(profile_id)).json()["items"]
        answer = f"I like how {first_company} runs its data platform."
        saved = client.put(
            answers_url(profile_id, offer["key"]),
            json={"answer": answer, "question_text_example": typed, "company": first_company},
        )
        same = client.post(
            MATCH,
            json={
                "questions": [
                    question(f"Why do you want to work at {other_company}?"),
                    question(f"Why do you want to work for {other_company}?"),  # other wording
                ],
                "job_id": other,
            },
        ).json()["items"]
    assert offer == {
        "key": offer["key"],
        "normalised": "why do you want to work at {company}",
        "legal": False,
    }
    assert offer["key"].startswith("q_")
    assert answers_before == []  # suggesting never saves
    assert saved.status_code == 200, saved.text
    assert (same[0]["status"], same[0]["value"], same[0]["key"]) == ("filled", answer, offer["key"])
    # Written for another company: filled, with a warning to read it first.
    assert same[0]["warning"] == f"It names {first_company}, the company you wrote it for."
    assert (same[1]["status"], same[1]["reason"]) == ("needs_answer", "unknown_question")


@pytest.mark.parametrize(
    "text",
    [
        "Are you a U.S. citizen?",
        "What visa do you currently hold?",
        "Describe your security clearance",
        "Do you have a disability?",
        "Have you ever been convicted of a crime?",
        # 81 on #225: standard wordings without the usual words
        "Will you now or in the future require an employer to file a petition on your behalf?",
        "Have you ever been charged with a crime?",
        "Have you ever been arrested?",
        "Do you consent to a background check?",
        "What are your pronouns?",
        # ed's list: if unsure, it is legal
        "Are you willing to take a drug test?",
        "Have you ever been convicted of a felony?",
        "What is your age?",
        "What is your date of birth?",
        "What is your salary history?",
        "Do you need an employer to sponsor your work visa?",
    ],
)
def test_co_prof_10_legal_questions_are_never_learned(world: World, text: str) -> None:
    with person(fresh_email()) as client:
        new_profile(client)
        assert suggest(client, text) | {"normalised": ""} == {
            "key": None,
            "normalised": "",
            "legal": True,
        }


def test_co_prof_10_a_question_the_bank_knows_keeps_its_key(world: World) -> None:
    with person(fresh_email()) as client:
        new_profile(client)
        known = suggest(client, "When can you start?")
    assert (known["key"], known["legal"]) == ("start_date", False)


def test_co_prof_10_a_past_date_in_a_saved_answer_is_flagged(world: World) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        typed = "What is your preferred interview time?"
        key = suggest(client, typed)["key"]
        client.put(answers_url(profile_id, key), json={"answer": "Any weekday after March 2020"})
        item = client.post(MATCH, json={"questions": [question(typed)]}).json()["items"][0]
    assert (item["status"], item["warning"]) == (
        "filled",
        "It names a date that has passed: March 2020.",
    )


def test_co_prof_10_a_made_up_learned_key_is_refused(world: World) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        bad = client.put(answers_url(profile_id, "q_not_a_hash"), json={"answer": "x"})
    assert bad.status_code == 422


async def test_co_prof_10_a_company_name_is_never_read_as_part_of_the_question(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    """ "Example Bank" once made the question look like one about a bank account (81 on #225)."""
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": "C2C only."})
    with person(fresh_email()) as client:
        new_profile(client)
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        company = job["company"]["name"]
        offer = suggest(client, f"Why do you want to work at {company}?", job["id"])
        plain = suggest(client, f"Why do you want to work at {company}?")
    assert offer["key"] is not None
    assert offer["key"].startswith("q_")
    assert offer["normalised"] == "why do you want to work at {company}"
    assert plain["key"] is None  # without the job, "bank" stays a private-number word

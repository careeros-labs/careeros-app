"""CO-ANS-07: "How did you hear about us?" from the job's real source in CareerOS, never invented,
and never "Referral" unless a referral is recorded (CO-CON-05; none can be recorded yet). Fictional
people and jobs."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import how_heard
from careeros_api.profile.schemas import FormQuestion
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

MATCH = "/api/v1/answers/match"
ASK = "How did you hear about this position?"
OPTIONS = ["LinkedIn", "Indeed", "Company website", "Recruiter or agency", "Referral", "Other"]


def q(options: list[str] | None = None) -> FormQuestion:
    return FormQuestion(text=ASK, field_type="select" if options else "text", options=options or [])


@pytest.mark.parametrize(
    ("source", "question", "value"),
    [
        (("company_site", None), q(OPTIONS), "Company website"),
        (("job_board", "LinkedIn Job Alerts"), q(OPTIONS), "LinkedIn"),
        (("job_board", "Indeed"), q(OPTIONS), "Indeed"),
        (("vendor_mail", "Apex Staffing"), q(OPTIONS), "Recruiter or agency"),
        (("company_site", None), q(), "Company website"),
        (("vendor_mail", "Apex Staffing"), q(), "Recruiter"),
        (("job_board", "Daily Jobs Digest"), q(), "Job board"),
    ],
)
def test_co_ans_07_the_answer_is_the_jobs_real_source(
    source: Any, question: FormQuestion, value: str
) -> None:
    item = how_heard.fill(source, question)
    assert (item.status, item.value, item.key) == ("filled", value, "how_heard")


def test_co_ans_07_a_job_board_named_website_is_not_the_company_website() -> None:
    item = how_heard.fill(("company_site", None), q(["Indeed", "Job board website", "Referral"]))
    assert item.status == "needs_answer"


@pytest.mark.anyio
async def test_co_ans_07_a_feed_job_under_its_own_employer_came_from_the_job_board(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        feed = await repo.ensure_company(conn, f"Remote Feed {marker}")
        employer = await repo.ensure_company(conn, f"Example Bank {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host) VALUES (%s, 'jobicy', %s, 'x')"
            " RETURNING id",
            (feed, f"https://jobicy.example/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        job = RawJob(
            source_job_id=f"{marker}-1",
            title=f"Data Engineer {marker}",
            url=f"https://jobs.example.com/{marker}/1",
            text="C2C only.",
        )
        await repo.upsert_postings(conn, (board[0], employer, "jobicy"), [job], datetime.now(UTC))
    with signed_in_client(fresh_email()) as client:
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        body = {
            "questions": [
                {"text": ASK, "field_type": "select", "options": [*OPTIONS, "Job board"]}
            ],
            "job_id": found["id"],
        }
        item = client.post(MATCH, json=body).json()["items"][0]
    assert (item["status"], item["value"]) == ("filled", "Job board")


def test_co_ans_07_no_source_or_no_matching_option_needs_the_person() -> None:
    assert how_heard.fill(None, q(OPTIONS)).reason == "never_filled"
    no_option = how_heard.fill(("company_site", None), q(["Friend", "Other"]))
    assert (no_option.status, no_option.reason) == ("needs_answer", "no_matching_option")
    # Two options could fit: the person picks, never a guess.
    two = how_heard.fill(("company_site", None), q(["Company website", "Careers page"]))
    assert two.status == "needs_answer"


@pytest.mark.anyio
async def test_co_ans_07_match_answers_with_the_job_and_only_then(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)  # public jobs from a company's own board
    with signed_in_client(fresh_email()) as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        body = {"questions": [{"text": ASK, "field_type": "select", "options": OPTIONS}]}
        with_job = client.post(MATCH, json={**body, "job_id": job["id"]}).json()["items"][0]
        without = client.post(MATCH, json=body).json()["items"][0]
        unknown = client.post(
            MATCH, json={**body, "job_id": "0193b0a0-0000-7000-8000-000000000000"}
        ).json()["items"][0]
    assert (with_job["status"], with_job["value"]) == ("filled", "Company website")
    assert (without["status"], without["reason"]) == ("needs_answer", "never_filled")
    assert (unknown["status"], unknown["reason"]) == ("needs_answer", "never_filled")

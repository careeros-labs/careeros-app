"""CO-ANS-06: "Have you worked for this company before?" is answered by code from what the person
confirmed, never guessed. Only "Yes" is ever filled; no record proves nothing. Work at a client
through a vendor is a check for the person. Every name is fictional."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.profile.test_engagement_confirm import confirm, upload
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

QUESTION = {
    "text": "Have you previously worked for this company?",
    "field_type": "radio",
    "options": ["Yes", "No"],
}


async def job_at(ingest_pool: AsyncConnectionPool, admin_db: str) -> tuple[str, str]:
    """A public job; returns (its id, its company's name as stored)."""
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT j.id, c.name FROM jobs j JOIN companies c ON c.id = j.company_id"
            " WHERE j.title = %s",
            (f"Java Developer {marker}",),
        ).fetchone()
    assert row is not None
    return str(row[0]), str(row[1])


def asked(client: TestClient, job_id: str | None) -> dict[str, Any]:
    answer = client.post("/api/v1/answers/match", json={"questions": [QUESTION], "job_id": job_id})
    assert answer.status_code == 200, answer.text
    item: dict[str, Any] = answer.json()["items"][0]
    return item


def person() -> str:
    return f"ravi.{uuid7().hex[-8:]}@example.com"


async def test_co_ans_06_a_w2_job_there_is_yes_with_both_names(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    job_id, company = await job_at(ingest_pool, admin_db)
    with signed_in_client(person()) as client:
        resume_id = upload(client)
        mine = {"employer_of_record": f"{company} Inc", "tax_type": "w2"}
        assert confirm(client, resume_id, 4, mine).status_code == 200
        item = asked(client, job_id)
    assert (item["status"], item["value"]) == ("filled", "Yes")
    assert f"{company} Inc" in item["proof"]  # as the person wrote it
    assert company in item["proof"]  # as the job names it
    assert "line 4" in item["proof"]


async def test_co_ans_06_a_contract_through_a_vendor_is_only_a_check(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    job_id, company = await job_at(ingest_pool, admin_db)
    with signed_in_client(person()) as client:
        resume_id = upload(client)
        mine = {
            "employer_of_record": "Ravi Tech LLC",
            "client": company,
            "vendor": "Vendor Y Staffing",
            "tax_type": "c2c",
        }
        assert confirm(client, resume_id, 4, mine).status_code == 200
        item = asked(client, job_id)
    assert item["status"] == "needs_answer"
    assert item["value"] is None
    assert item["proof"].startswith("Check:")
    assert "Vendor Y Staffing" in item["proof"]


async def test_co_ans_06_no_record_is_never_no(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    job_id, _ = await job_at(ingest_pool, admin_db)
    with signed_in_client(person()) as client:
        resume_id = upload(client)
        mine = {"employer_of_record": "Another Example Corp", "tax_type": "w2"}
        assert confirm(client, resume_id, 4, mine).status_code == 200
        item = asked(client, job_id)
        no_job = asked(client, None)
    for found in (item, no_job):
        assert (found["status"], found["value"], found["reason"]) == (
            "needs_answer",
            None,
            "never_filled",
        )
        assert found["proof"] is None


def test_co_ans_06_a_direct_job_at_the_end_client_is_only_a_check_on_a_vendor_form() -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(
        text="Have you previously worked for TechVendor Inc?",
        field_type="radio",
        options=["Yes", "No"],
    )
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Example Bank", tax_type="w2"))]
    item = worked_before(base, q, "TechVendor Inc", "Example Bank", entry)
    assert (item.status, item.value) == ("needs_answer", None)
    assert item.proof is not None
    assert item.proof.startswith("Check:")
    assert "TechVendor Inc" in item.proof


def test_co_ans_06_a_question_naming_another_company_is_never_filled() -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(
        text="Have you ever worked for Other Corp?", field_type="radio", options=["Yes", "No"]
    )
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Example Bank", tax_type="w2"))]
    item = worked_before(base, q, "Example Bank", None, entry)
    assert item.status == "needs_answer"


def test_co_ans_06_a_saved_answer_is_kept_and_only_gets_a_check() -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(text="Have you worked here before?", field_type="radio", options=["Yes", "No"])
    saved = MatchItem(
        key="worked_here_before", status="filled", value="No", legal=False, reason=None
    )
    entry = [(4, EngagementIn(employer_of_record="Example Bank", tax_type="w2"))]
    item = worked_before(saved, q, "Example Bank", None, entry)
    assert (item.status, item.value) == ("filled", "No")
    assert item.proof is not None
    assert item.proof.startswith("Check:")


@pytest.mark.parametrize(
    "text",
    [
        "Have you previously worked for google?",
        "Were you ever employed at iRobot?",
        "Have you worked with eBay before?",
        "Have you ever worked for n8n in any role?",
    ],
)
def test_co_ans_06_any_other_company_name_is_never_filled(text: str) -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(text=text, field_type="radio", options=["Yes", "No"])
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Acme Corp", tax_type="w2"))]
    assert worked_before(base, q, "Acme Corp", None, entry).status == "needs_answer"


@pytest.mark.parametrize(
    "text",
    [
        "Have you previously worked for Acme Corp?",
        "Have you worked for us before?",
        "Have you ever worked for this company before?",
        "Were you employed by Acme Corporation?",
        "Previously employed here? (Acme Corp, LLC)",
        "Have you worked for Acme Corp or any of its subsidiaries?",
    ],
)
def test_co_ans_06_this_company_by_any_name_is_filled(text: str) -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(text=text, field_type="radio", options=["Yes", "No"])
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Acme Corp", tax_type="w2"))]
    assert worked_before(base, q, "Acme Corp", None, entry).value == "Yes"


@pytest.mark.parametrize(
    "text",
    [
        "Have you been employed by Acme Corp in the last 12 months?",
        "Have you worked for us in the past 6 months?",
        "Have you worked for this company within the last 2 years?",
        "Have you worked for Acme Corp since 2023?",
        "Are you currently employed by Acme Corp?",
        "Have you recently worked for us?",
    ],
)
def test_co_ans_06_a_time_window_is_only_a_check(text: str) -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(text=text, field_type="radio", options=["Yes", "No"])
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Acme Corp", tax_type="w2"))]
    item = worked_before(base, q, "Acme Corp", None, entry)
    assert item.status == "needs_answer"
    assert item.proof is not None
    assert "time" in item.proof


def test_co_ans_06_a_leading_the_still_names_this_company() -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(
        text="Have you been employed by the Acme Corp?", field_type="radio", options=["Yes", "No"]
    )
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Acme Corp", tax_type="w2"))]
    assert worked_before(base, q, "Acme Corp", None, entry).value == "Yes"


@pytest.mark.parametrize(
    "text",
    ["Have you worked for Acme Corp in 2024?", "Have you worked for Acme Corp during 2022-2023?"],
)
def test_co_ans_06_a_named_year_is_a_time_window(text: str) -> None:
    from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem
    from careeros_api.profile.worked_before import worked_before

    q = FormQuestion(text=text, field_type="radio", options=["Yes", "No"])
    base = MatchItem(
        key="worked_here_before",
        status="needs_answer",
        value=None,
        legal=False,
        reason="never_filled",
    )
    entry = [(4, EngagementIn(employer_of_record="Acme Corp", tax_type="w2"))]
    assert worked_before(base, q, "Acme Corp", None, entry).status == "needs_answer"

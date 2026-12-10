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

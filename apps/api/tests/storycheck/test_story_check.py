"""Same-story check: what the vendor's mail, the RTR and the offer say about one application,
side by side. Only stored, labelled values are compared; a warning, never a block."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.mail import repo as mail_repo
from careeros_api.mailjobs import Message
from careeros_api.mailjobs.vendor import vendor_job
from careeros_api.platform.db import scoped_tx
from tests.conftest import Person, World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

MAILED = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)


def bank() -> str:
    """Each test its own end client: mail jobs and RTRs are never wiped between tests."""
    return f"Example Bank {uuid7().hex[-8:]}"


async def mailed_job(pool: AsyncConnectionPool, who: Person, client: str, lines: str) -> UUID:
    """A vendor's requirement mail kept as a job, as the mail sync keeps it."""
    text = f"Job Title: Python Developer\nEnd Client: {client}\n{lines}\n\nRegards,\nMeera"
    msg = Message("Meera Shah <meera@bluepeak.example>", "Python Developer", MAILED, text)
    job = vendor_job(msg)
    assert job is not None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await mail_repo._job(conn, mail_repo.Scope(who.workspace_id, who.user_id), job)


def applied(client: TestClient, job_id: UUID) -> str:
    made = client.post("/api/v1/applications", json={"job_id": str(job_id)})
    assert made.status_code in (200, 201), made.text
    return str(made.json()["id"])


def rtr(client: TestClient, job_id: UUID, end_client: str, **fields: Any) -> None:
    made = client.post(
        "/api/v1/rtr",
        json={"vendor": "Apex Staffing", "title": "Python Developer", "job_id": str(job_id)}
        | {"end_client": end_client}
        | fields,
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert made.status_code == 201, made.text


def offer(client: TestClient, application_id: str, **fields: Any) -> None:
    made = client.post("/api/v1/offers", json={"application_id": application_id} | fields)
    assert made.status_code == 201, made.text


def check(client: TestClient, application_id: str) -> Any:
    got = client.get(f"/api/v1/applications/{application_id}/story-check")
    assert got.status_code == 200, got.text
    return got.json()


def field(answer: Any, name: str) -> Any:
    return next((d for d in answer["differences"] if d["field"] == name), None)


async def test_co_story_a_rate_cut_between_the_mail_and_the_rtr_is_flagged_with_both_quotes(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Rate: $70/hr C2C")
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        rtr(client, job, client_name, rate_per_hour="65.00", tax_term="c2c")
        answer = check(client, app)
    rate = field(answer, "rate")
    assert answer["all_consistent"] is False
    assert rate["level"] == "differs"
    assert rate["different_tax_terms"] is False
    by_source = {v["source"]: v for v in rate["values"]}
    assert by_source["vendor_mail"]["quote"] == "$70/hr C2C"
    assert by_source["vendor_mail"]["value"] == "$70/hr"
    assert datetime.fromisoformat(by_source["vendor_mail"]["at"]) == MAILED
    assert by_source["vendor_mail"]["vendor"] == "Meera Shah"
    assert "65" in by_source["rtr"]["quote"]
    assert by_source["rtr"]["vendor"] == "Apex Staffing"
    assert field(answer, "tax_term") is None  # both say C2C
    assert field(answer, "client") is None


async def test_co_story_the_same_rate_and_length_in_other_words_are_not_flagged(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(
        app_pool, world.ravi, client_name, "Rate: $70/hr C2C\nDuration: 6 months"
    )
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        rtr(
            client,
            job,
            f"{client_name}, Inc.",
            rtr_text="Rate: 70 per hour on Corp-to-Corp\nDuration: 26 weeks",
        )
        offer(client, app, rate_amount="70", tax_term="c2c", duration_months=6)
        answer = check(client, app)
    assert answer["differences"] == []
    assert answer["all_consistent"] is True
    assert sorted(answer["sources_read"]) == ["offer", "rtr", "vendor_mail"]
    assert {"rate", "tax_term", "duration"} <= set(answer["fields_compared"])


async def test_co_story_two_rtrs_from_two_vendors_at_different_rates_are_flagged(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Location: Dallas, TX")
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        # The first RTR has run out, so a second vendor may hold one for the same opening.
        old = {"signed_at": "2026-09-01T15:00:00Z", "expires_on": "2026-10-01"}
        rtr(client, job, client_name, rate_per_hour="70.00", tax_term="c2c", **old)
        rtr(client, job, client_name, vendor="Blue Peak", rate_per_hour="65.00", tax_term="c2c")
        answer = check(client, app)
    rate = field(answer, "rate")
    assert rate["level"] == "differs"
    assert {v["vendor"] for v in rate["values"]} == {"Apex Staffing", "Blue Peak"}
    assert answer["sources_read"] == ["vendor_mail", "rtr"]  # kinds, once each
    assert "rate" in answer["fields_compared"]


async def test_co_story_a_duration_of_6_against_12_months_is_flagged(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Duration: 12 months")
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        rtr(client, job, client_name, rtr_text="Duration: 6 months")
        answer = check(client, app)
    duration = field(answer, "duration")
    assert duration["level"] == "differs"
    assert {(v["source"], v["quote"]) for v in duration["values"]} == {
        ("vendor_mail", "12 months"),
        ("rtr", "6 months"),
    }
    assert answer["all_consistent"] is False


async def test_co_story_a_missing_value_is_never_invented(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Rate: Open, C2C only")
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        rtr(client, job, client_name, rate_per_hour="65.00", rtr_text="Duration: 6 months")
        answer = check(client, app)
    rate, duration = field(answer, "rate"), field(answer, "duration")
    assert answer["all_consistent"] is True  # nothing differs; gaps are only shown
    assert (rate["level"], duration["level"]) == ("missing", "missing")
    assert [v["source"] for v in rate["values"]] == ["rtr"]
    assert rate["missing_in"] == ["vendor_mail"]
    assert [v["source"] for v in duration["values"]] == ["rtr"]


async def test_co_story_different_tax_terms_are_shown_as_such(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Rate: $70/hr C2C")
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, job)
        offer(client, app, rate_amount="60", tax_term="w2", end_client=client_name)
        answer = check(client, app)
    assert field(answer, "tax_term")["level"] == "differs"
    assert field(answer, "rate")["different_tax_terms"] is True


async def test_h7_another_persons_application_gives_404_and_sign_in_is_needed(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = bank()
    job = await mailed_job(app_pool, world.ravi, client_name, "Rate: $70/hr C2C")
    with signed_in_client("ravi@example.com") as ravi:
        app = applied(ravi, job)
        ravi.cookies.clear()
        signed_out = ravi.get(f"/api/v1/applications/{app}/story-check")
    with signed_in_client("meera@example.com") as meera:
        other = meera.get(f"/api/v1/applications/{app}/story-check")
        unknown = meera.get(f"/api/v1/applications/{uuid7()}/story-check")
    assert signed_out.status_code == 401
    assert (other.status_code, unknown.status_code) == (404, 404)
    assert other.json()["error"]["code"] == "not_found"

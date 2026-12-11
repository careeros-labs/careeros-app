"""CO-INT-06: STAR stories only from confirmed evidence, a visible gap otherwise.
CO-INT-09: the vendor-screen card before a vendor screen. Fictional people and jobs."""

from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.vendor_card import money
from tests.conftest import World
from tests.evidence.test_interview import wants
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio

NEXT_WEEK = datetime.now(UTC) + timedelta(days=7)


async def test_co_int_06_each_needed_skill_gets_its_own_story_or_a_visible_gap(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot and Kafka. Python a plus. C2C.")
    with signed_in_client(fresh_email()) as client:
        wants(client, marker, ["Kafka", "Python"])
        story = client.post(
            "/api/v1/evidence",
            json={
                "situation": "Orders arrived late.",
                "action": "Built Kafka consumers.",
                "result": "Orders arrive in seconds.",
                "skills": ["Kafka"],
            },
        ).json()
        draft = client.post(  # a draft nobody confirmed proves nothing
            "/api/v1/evidence", json={"action": "Wrote Python jobs.", "skills": ["Python"]}
        ).json()
        client.patch(
            f"/api/v1/evidence/{draft['id']}", json={"verified": False}, headers={"If-Match": "1"}
        )
        java = next(a for a in applications(client, marker) if "Java" in a["job"]["title"])
        made = add(client, java["id"], round_type="client_technical", starts_at=at(NEXT_WEEK))
        star = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 30}).json()[
            "star"
        ]
    by = {s["skill"]: s for s in star}
    assert by["Kafka"]["gap"] is False
    assert by["Kafka"]["evidence_id"] == story["id"]
    assert (by["Kafka"]["situation"], by["Kafka"]["action"], by["Kafka"]["result"]) == (
        "Orders arrived late.",
        "Built Kafka consumers.",
        "Orders arrive in seconds.",
    )
    assert by["Python"]["gap"] is True
    assert by["Python"]["evidence_id"] is None
    assert by["Python"]["action"] is None  # never invented
    assert "Evidence" in by["Python"]["missing"]


def test_co_int_09_money_is_shown_exactly() -> None:
    assert money("85.00", "USD", "hour") == "85.00 USD per hour"


async def test_co_int_09_a_vendor_screen_shows_the_card_and_other_rounds_do_not(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        profile = client.post("/api/v1/profiles", json={"name": "Main"}).json()
        base = f"/api/v1/profiles/{profile['id']}"
        prefs = {
            "titles": ["Data Engineer"],
            "rate_floors": [
                {"tax_term": "c2c", "amount": "85.00", "currency": "USD", "period": "hour"},
                {"tax_term": "w2", "amount": "70.00", "currency": "USD", "period": "hour"},
                {"tax_term": "full_time", "amount": "150000", "currency": "USD", "period": "year"},
            ],
            "work_status": "green_card",
            "work_status_consent": True,
        }
        assert client.put(f"{base}/preferences", json=prefs).status_code == 200
        client.put(f"{base}/contact", json={"city": "Dallas", "state": "TX"})
        client.put(f"{base}/answers/start_date", json={"answer": "4 January 2027"})
        app = applications(client, marker)[0]
        screen = add(client, app["id"], round_type="vendor_screen", starts_at=at(NEXT_WEEK))
        tech = add(
            client,
            app["id"],
            round_type="client_technical",
            starts_at=at(NEXT_WEEK + timedelta(days=1)),
        )
        url = "/api/v1/rounds/{}/prep"
        before = client.get(url.format(screen["id"]), params={"minutes": 10}).json()["vendor_card"]
        client.post(
            "/api/v1/rtr",
            json={
                "vendor": "Apex Staffing",
                "title": app["job"]["title"],
                "job_id": app["job"]["id"],
            },
            headers={"Idempotency-Key": str(uuid7())},
        )
        card = client.get(url.format(screen["id"]), params={"minutes": 10}).json()["vendor_card"]
        other = client.get(url.format(tech["id"]), params={"minutes": 10}).json()["vendor_card"]
    assert other is None
    assert before["rtr"] == "none"
    assert before["rtr_vendor"] is None
    assert card["rtr"] == "active"
    assert card["rtr_vendor"] == "Apex Staffing"
    assert [r["tax_term"] for r in card["rates"]] == ["c2c", "w2"]  # contract terms only
    assert card["rates"][0]["text"] == "85.00 USD per hour"
    assert card["work_status"] == "Green card holder (US permanent resident)"
    assert card["start_date"] == "4 January 2027"
    assert card["location"] == "Dallas, TX"
    assert card["missing"] == []


async def test_co_int_09_unknown_facts_are_listed_never_guessed(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], round_type="prime_screen", starts_at=at(NEXT_WEEK))
        card = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 10}).json()[
            "vendor_card"
        ]
        client.cookies.clear()
        anonymous = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 10})
    assert card["rates"] == []
    assert card["work_status"] is None
    assert card["start_date"] is None
    assert len(card["missing"]) >= 3
    assert anonymous.status_code == 401

"""The insurance (COI) tracker: policies with sealed numbers and an expiry status, and each
contract's required cover checked against them. Private to the workspace."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid7

import psycopg
from fastapi.testclient import TestClient

from careeros_api.offers import insurance
from tests.conftest import World
from tests.support.client import signed_in_client

POLICIES = "/api/v1/insurance/policies"
TODAY = datetime.now(UTC).date()  # the app counts days in UTC


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def policy(client: TestClient, **fields: Any) -> Any:
    body = {
        "kind": "professional_liability",
        "insurer": "Example Mutual",
        "limit_amount": "1000000",
        "expires_on": day(200),
    } | fields
    made = client.post(POLICIES, json=body)
    assert made.status_code == 201, made.text
    return made.json()


def contract(client: TestClient) -> Any:
    offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    ).json()


def test_co_ctr_07_a_policy_keeps_its_number_sealed_and_says_when_it_expires(
    admin_db: str, world: World
) -> None:
    secret = f"PL-{uuid7().hex[-10:]}"
    with signed_in_client(f"lina+{uuid7().hex[-6:]}@example.com") as client:
        soon = policy(client, policy_number=secret, expires_on=day(20))
        later = policy(client, kind="general_liability", expires_on=day(300))
        gone = policy(client, kind="cyber", expires_on=day(-1))
        listed_answer = client.get(POLICIES)
        listed = [p["id"] for p in listed_answer.json()["items"]]
        one = client.get(f"{POLICIES}/{soon['id']}").json()
        cleared = client.patch(f"{POLICIES}/{later['id']}", json={"policy_number": None}).json()
        removed = client.delete(f"{POLICIES}/{gone['id']}")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text FROM insurance_policies t WHERE id = %s", (soon["id"],)
        ).fetchone()
    assert row is not None
    assert secret not in row[0]
    # Only a single-policy read shows the whole number; every other answer shows the last 4.
    assert soon["policy_number"] == f"•••• {secret[-4:]}"
    assert secret not in listed_answer.text
    assert one["policy_number"] == secret
    assert (soon["status"], soon["days_left"]) == ("expiring", 20)
    assert (later["status"], gone["status"]) == ("ok", "expired")
    assert listed[:3] == [gone["id"], soon["id"], later["id"]]  # soonest expiry first
    assert cleared["policy_number"] is None
    assert removed.status_code == 204


def test_co_ctr_07_a_contracts_required_cover_is_checked_against_the_policies(
    world: World,
) -> None:
    with signed_in_client(f"arjun+{uuid7().hex[-6:]}@example.com") as client:
        c = contract(client)
        url = f"/api/v1/contracts/{c['id']}/insurance"
        needs = client.post(
            url, json={"kind": "professional_liability", "minimum_amount": "2000000"}
        )
        missing = needs.json()["requirements"][0]
        policy(client, limit_amount="1000000")
        low = client.get(url).json()["requirements"][0]
        good = policy(client, limit_amount="2000000", expires_on=day(10))
        expiring = client.get(url).json()["requirements"][0]
        client.patch(f"{POLICIES}/{good['id']}", json={"expires_on": day(400)})
        fine = client.get(url).json()["requirements"][0]
        twice = client.post(url, json={"kind": "professional_liability", "minimum_amount": "1"})
        client.post(url, json={"kind": "workers_comp", "minimum_amount": "500000"})
        policy(client, kind="workers_comp", limit_amount="1000000", expires_on=day(-5))
        expired = next(
            r for r in client.get(url).json()["requirements"] if r["kind"] == "workers_comp"
        )
        gone = client.delete(f"{url}/{expired['id']}")
        left = [r["kind"] for r in client.get(url).json()["requirements"]]
    assert needs.status_code == 201
    assert (missing["status"], missing["policy"]) == ("missing", None)
    assert low["status"] == "too_low"
    assert "$2,000,000" in low["message"]
    assert "$1,000,000" in low["message"]
    assert (expiring["status"], expiring["policy"]["id"]) == ("expiring", good["id"])
    assert (fine["status"], fine["policy"]["id"]) == ("ok", good["id"])
    assert twice.status_code == 409
    assert expired["status"] == "expired"
    assert gone.status_code == 204
    assert left == ["professional_liability"]


def test_h7_another_workspace_cannot_see_or_use_insurance(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        mine = policy(ravi, insurer="Ravi Mutual")
        c = contract(ravi)
    with signed_in_client("meera@example.com") as meera:
        listed = [p["id"] for p in meera.get(POLICIES).json()["items"]]
        change = meera.patch(f"{POLICIES}/{mine['id']}", json={"insurer": "Taken"})
        gone = meera.delete(f"{POLICIES}/{mine['id']}")
        read = meera.get(f"/api/v1/contracts/{c['id']}/insurance")
        add = meera.post(
            f"/api/v1/contracts/{c['id']}/insurance",
            json={"kind": "cyber", "minimum_amount": "1"},
        )
    assert mine["id"] not in listed
    assert {change.status_code, gone.status_code, read.status_code, add.status_code} == {404}


def test_co_ctr_07_cents_show_when_the_cover_is_not_whole_dollars() -> None:
    from careeros_api.offers.insurance import _dollars

    assert _dollars(Decimal("2000000")) == "$2,000,000"
    assert _dollars(Decimal("1999999.50")) == "$1,999,999.50"


def test_co_ctr_07_a_contracts_insurance_never_shows_a_whole_policy_number(world: World) -> None:
    secret = f"GL-{uuid7().hex[-10:]}"
    with signed_in_client(f"sam+{uuid7().hex[-6:]}@example.com") as client:
        c = contract(client)
        policy(client, kind="general_liability", policy_number=secret)
        url = f"/api/v1/contracts/{c['id']}/insurance"
        client.post(url, json={"kind": "general_liability", "minimum_amount": "1"})
        answer = client.get(url)
    assert secret not in answer.text
    assert answer.json()["requirements"][0]["policy"]["policy_number"] == f"•••• {secret[-4:]}"


def test_a_short_policy_number_is_hidden_whole() -> None:
    # Showing the last 4 of a 5-character number would show almost all of it.
    assert insurance.mask("PL-12") == "••••"
    assert insurance.mask("PL-1234") == "••••"
    assert insurance.mask("PL-12345") == "•••• 2345"

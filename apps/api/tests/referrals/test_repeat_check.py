"""Referral ledger: a warning before asking the same person twice within 30 days."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient

from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
ASK = {"company": "Example Bank", "asked_on": "2026-12-01"}


def new_email() -> str:
    return f"rep-{uuid7().hex[-10:]}@example.com"


def person(client: TestClient, name: str) -> dict[str, Any]:
    made = client.post("/api/v1/contacts", json={"name": name, "role": "referral"})
    assert made.status_code == 201, made.text
    body: dict[str, Any] = made.json()
    return body


def ask(client: TestClient, contact_id: str, asked_on: str) -> None:
    made = client.post(
        f"/api/v1/contacts/{contact_id}/referrals", json={**ASK, "asked_on": asked_on}
    )
    assert made.status_code == 201, made.text


def test_co_con_05_asking_the_same_person_within_30_days_is_flagged(world: World) -> None:
    with signed_in_client(new_email()) as client:
        priya = person(client, "Priya")
        sam = person(client, "Sam")
        check = f"/api/v1/contacts/{priya['id']}/referral-check"
        before = client.get(check, params={"on": "2026-12-10"}).json()
        ask(client, priya["id"], "2026-12-01")
        ask(client, priya["id"], "2026-11-20")
        inside = client.get(check, params={"on": "2026-12-10"}).json()
        edge = client.get(check, params={"on": "2026-12-30"}).json()
        later = client.get(check, params={"on": "2026-12-31"}).json()
        sams = f"/api/v1/contacts/{sam['id']}/referral-check"
        other = client.get(sams, params={"on": "2026-12-10"})
        missing = client.get(f"/api/v1/contacts/{uuid7()}/referral-check")
    assert before == {"recent_ask_on": None, "ask_again_on": None}
    assert inside == {"recent_ask_on": "2026-12-01", "ask_again_on": "2026-12-31"}
    assert edge["recent_ask_on"] == "2026-12-01"
    assert later == {"recent_ask_on": None, "ask_again_on": None}
    assert other.json()["recent_ask_on"] is None
    assert missing.status_code == 404


def test_h7_another_workspace_cannot_check_my_contact(world: World) -> None:
    with signed_in_client(new_email()) as client:
        priya = person(client, "Priya")
    with signed_in_client(new_email()) as other:
        response = other.get(f"/api/v1/contacts/{priya['id']}/referral-check")
    assert response.status_code == 404

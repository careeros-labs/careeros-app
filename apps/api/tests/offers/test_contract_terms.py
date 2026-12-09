"""The contract term checklist: 11 fixed items with what to look for, each marked by the person,
never a legal verdict, and private to the workspace."""

from typing import Any
from uuid import uuid7

from fastapi.testclient import TestClient

from tests.conftest import World
from tests.support.client import signed_in_client


def contract(client: TestClient) -> Any:
    offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    ).json()


def test_co_ctr_terms_start_unchecked_and_keep_each_mark(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = contract(client)
        url = f"/api/v1/contracts/{made['id']}/terms"
        fresh = client.get(url).json()
        client.patch(url, json={"items": {"pay_when_paid": "in_contract", "non_compete": "ask"}})
        later = client.patch(url, json={"items": {"insurance": "not_in_contract"}}).json()
    assert len(fresh["items"]) == 11
    assert {i["state"] for i in fresh["items"]} == {"unchecked"}
    assert (fresh["checked"], fresh["to_ask"]) == (0, 0)
    states = {i["item"]: i["state"] for i in later["items"]}
    assert (states["pay_when_paid"], states["non_compete"], states["insurance"]) == (
        "in_contract",
        "ask",
        "not_in_contract",
    )
    assert (later["checked"], later["to_ask"]) == (3, 1)
    assert all(i["label"] and i["what_to_check"] for i in later["items"])
    assert "not legal advice" in later["note"].lower()


def test_h7_another_workspace_cannot_read_or_mark(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(ravi)
    with signed_in_client("meera@example.com") as meera:
        url = f"/api/v1/contracts/{made['id']}/terms"
        read = meera.get(url)
        marked = meera.patch(url, json={"items": {"renewal": "ask"}})
    assert (read.status_code, marked.status_code) == (404, 404)

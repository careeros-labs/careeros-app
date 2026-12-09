"""Accepting an offer answers "not built" until contracts exist."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ofr_08_accept_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        no_key = client.post(f"/api/v1/offers/{uuid7()}/accept", json={})
        accepted = client.post(
            f"/api/v1/offers/{uuid7()}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
        )
        listed = client.get("/api/v1/contracts")
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert (accepted.status_code, listed.status_code) == (501, 501)

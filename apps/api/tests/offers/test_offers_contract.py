"""The offer cards answer "not built" until they exist."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ofr_03_offers_say_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/offers", json={"rate_amount": "85", "tax_term": "c2c"})
        five = client.get(
            "/api/v1/offers/compare", params={"ids": [str(uuid7()) for _ in range(5)]}
        )
    assert (made.status_code, made.json()["error"]["code"]) == (501, "not_built")
    assert five.status_code == 422

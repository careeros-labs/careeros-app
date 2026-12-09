"""The contract term checklist answers "not built" until it exists."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_terms_say_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        read = client.get(f"/api/v1/contracts/{uuid7()}/terms")
        odd = client.patch(
            f"/api/v1/contracts/{uuid7()}/terms", json={"items": {"vacation": "ask"}}
        )
    assert read.status_code == 501
    assert odd.status_code == 422

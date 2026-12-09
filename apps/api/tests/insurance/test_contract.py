"""The insurance tracker answers "not built" until it exists."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_07_insurance_says_not_built_yet(world: World) -> None:
    policy = {
        "kind": "professional_liability",
        "insurer": "Example Mutual",
        "limit_amount": "1000000",
        "expires_on": "2027-06-30",
    }
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/insurance/policies", json=policy)
        odd = client.post("/api/v1/insurance/policies", json=policy | {"kind": "pet"})
        needs = client.get(f"/api/v1/contracts/{uuid7()}/insurance")
    assert (made.status_code, needs.status_code) == (501, 501)
    assert odd.status_code == 422

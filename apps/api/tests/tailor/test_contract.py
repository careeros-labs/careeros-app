"""The tailoring contract answers "not built" until the drafting step exists."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_tlr_01_tailoring_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        started = client.post(
            f"/api/v1/jobs/{uuid7()}/tailor",
            json={"resume_id": str(uuid7()), "strength": "honest"},
            headers={"Idempotency-Key": str(uuid7())},
        )
        document = client.get(f"/api/v1/documents/{uuid7()}")
        no_key = client.post(f"/api/v1/jobs/{uuid7()}/tailor", json={"resume_id": str(uuid7())})
        wild = client.post(
            f"/api/v1/jobs/{uuid7()}/tailor",
            json={"resume_id": str(uuid7()), "strength": "aggressive"},
            headers={"Idempotency-Key": str(uuid7())},
        )
    assert (started.status_code, started.json()["error"]["code"]) == (501, "not_built")
    assert document.status_code == 501
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert wild.status_code == 422  # there is no level that allows invention

"""The RTR ledger contract answers "not built" until the ledger exists."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client

RTR = {"vendor": "Apex Staffing", "title": "Python Developer", "end_client": "Example Bank"}


def test_co_rtr_01_ledger_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        logged = client.post("/api/v1/rtr", json=RTR, headers={"Idempotency-Key": str(uuid7())})
        no_key = client.post("/api/v1/rtr", json=RTR)
        listed = client.get("/api/v1/rtr")
        checked = client.post("/api/v1/rtr/check", json=RTR)
        reworded = client.patch(f"/api/v1/rtr/{uuid7()}", json={"rtr_text": "changed later"})
    assert (logged.status_code, logged.json()["error"]["code"]) == (501, "not_built")
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert (listed.status_code, checked.status_code) == (501, 501)
    assert reworded.status_code == 422  # the signed text can never be changed

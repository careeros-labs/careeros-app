"""Extensions, status changes and reminders answer "not built" until they exist."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_02_contract_life_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        extended = client.post(
            f"/api/v1/contracts/{uuid7()}/extensions", json={"end_date": "2027-12-31"}
        )
        reminders = client.get("/api/v1/reminders")
        odd = client.patch(f"/api/v1/contracts/{uuid7()}", json={"status": "extended"})
    assert (extended.status_code, reminders.status_code) == (501, 501)
    assert odd.status_code == 422  # extended only comes from adding an extension

"""Timesheets answer "not built" until they exist."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_05_timesheets_say_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = client.post(
            "/api/v1/timesheets",
            json={"contract_id": str(uuid7()), "week_start": "2027-03-01", "hours": "40"},
        )
        too_many = client.post(
            "/api/v1/timesheets",
            json={"contract_id": str(uuid7()), "week_start": "2027-03-01", "hours": "169"},
        )
    assert made.status_code == 501
    assert too_many.status_code == 422

"""The money-due list answers "not built" until it exists."""

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_02_money_due_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.get("/api/v1/money/due")
    assert answer.status_code == 501

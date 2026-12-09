"""The rate converter answers "not built" until its maths exists."""

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ofr_01_converter_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.post("/api/v1/rates/convert", json={"amount": "75", "from_tax_type": "c2c"})
        odd = client.post("/api/v1/rates/convert", json={"amount": "75", "from_tax_type": "h1b"})
    assert (answer.status_code, answer.json()["error"]["code"]) == (501, "not_built")
    assert odd.status_code == 422

"""The vendor contract answers "not built" until the vendor records exist."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/network/vendors"


def test_co_ven_07_vendors_say_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = client.post(URL, json={"name": "Apex Staffing", "kind": "prime_vendor"})
        listed = client.get(URL)
        one = client.get(f"{URL}/{uuid7()}")
        odd = client.post(URL, json={"name": "Apex", "kind": "scammer"})
    assert (made.status_code, made.json()["error"]["code"]) == (501, "not_built")
    assert (listed.status_code, one.status_code) == (501, 501)
    assert odd.status_code == 422

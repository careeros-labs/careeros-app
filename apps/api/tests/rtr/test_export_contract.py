"""The RTR export answers "not built" until it exists."""

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_rtr_05_export_says_not_built_yet(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        exported = client.get("/api/v1/rtr/export.csv")
        checked = client.post("/api/v1/rtr/check", json={"vendor": "Apex", "title": "SRE"}).json()
    assert (exported.status_code, exported.json()["error"]["code"]) == (501, "not_built")
    assert (checked["vendor_avoided"], checked["avoid_reason"]) == (False, None)

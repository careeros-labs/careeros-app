"""The invoice tracker answers "not built" until it exists."""

from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_ctr_06_invoices_say_not_built_yet(world: World) -> None:
    invoice = {
        "contract_id": str(uuid7()),
        "number": "INV-1",
        "period_start": "2027-02-01",
        "period_end": "2027-02-28",
        "amount": "13600.00",
    }
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/invoices", json=invoice)
        floaty = client.post("/api/v1/invoices", json=invoice | {"amount": "13600.005"})
        summary = client.get("/api/v1/invoices/summary")
    assert (made.status_code, summary.status_code) == (501, 501)
    assert floaty.status_code == 422  # cents only

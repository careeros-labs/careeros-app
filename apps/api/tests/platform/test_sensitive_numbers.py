"""Numbers CareerOS never keeps: SSN, ITIN, bank routing, full EIN and account numbers. Every
number here is fictional or a published test value (078-05-1120 is the famous sample SSN;
011000015 and 021000021 are public routing numbers)."""

import json
from typing import Any
from uuid import uuid7

import pytest

from careeros_api.platform.sensitive import find
from tests.conftest import World
from tests.support.client import signed_in_client


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("My SSN is 078-05-1120.", "a Social Security number"),
        ("ssn 078 05 1120", "a Social Security number"),
        ("ITIN 912-70-1234", "an ITIN"),
        ("Routing 011000015", "a bank routing number"),
        ("ABA:021000021 please", "a bank routing number"),
        ("EIN 12-3456789", "a full EIN"),
        ("Account #: 000123456789", "a bank account number"),
        ("acct no. 98765432", "a bank account number"),
    ],
)
def test_co_ctr_04_finds_each_kind(text: str, kind: str) -> None:
    assert find(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "000-12-3456 is not a real SSN",
        "666-12-3456 is not a real SSN",
        "Call 214-555-0199 after 5",
        "Rate $85.00/hr C2C, net 45, start 2027-02-28",
        "Invoice INV-2027-0042 for 160 hours",
        "Reference 123456789",
        "The account manager has 12 years here",
        "",
    ],
)
def test_co_ctr_04_ordinary_text_passes(text: str) -> None:
    assert find(text) is None


def refused(answer: Any, field: list[str | int]) -> None:
    assert answer.status_code == 422, answer.text
    error = answer.json()["error"]
    assert error["code"] == "validation_failed"
    assert error["details"]["fields"][0]["loc"][-len(field) :] == field
    # The random request_id is left out: hex like "...0781120..." would match by chance.
    shown = json.dumps({k: v for k, v in error.items() if k != "request_id"})
    for digits in ("078", "1120", "021000021", "000123456789"):
        assert digits not in shown  # never echoed back


def test_co_ctr_04_every_money_record_refuses_them(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr = client.post(
            "/api/v1/rtr",
            json={"vendor": "Apex", "title": "SRE", "notes": "SSN 078-05-1120"},
            headers={"Idempotency-Key": str(uuid7())},
        )
        vendor = client.post(
            "/api/v1/network/vendors", json={"name": "Apex", "notes": "Account #: 000123456789"}
        )
        offer = client.post(
            "/api/v1/offers",
            json={"tax_term": "c2c", "rate_amount": "80", "vendor_chain": ["Apex 021000021"]},
        )
        fine = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "80"}).json()
        note = client.patch(f"/api/v1/offers/{fine['id']}", json={"notes": "routing 021000021"})
        contract = client.post(
            f"/api/v1/offers/{fine['id']}/accept",
            json={},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
        reason = client.patch(
            f"/api/v1/contracts/{contract['id']}", json={"end_reason": "W-9 had 078-05-1120"}
        )
        invoice = client.post(
            "/api/v1/invoices",
            json={
                "contract_id": contract["id"],
                "number": "021000021",
                "period_start": "2027-02-01",
                "period_end": "2027-02-28",
                "amount": "1.00",
            },
        )
    refused(rtr, ["notes"])
    refused(vendor, ["notes"])
    refused(offer, ["vendor_chain", 0])
    refused(note, ["notes"])
    refused(reason, ["end_reason"])
    refused(invoice, ["number"])

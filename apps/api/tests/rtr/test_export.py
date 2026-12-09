"""The RTR export (the user's own proof, opened) and the avoided-vendor warning."""

import csv
import io
from uuid import uuid7

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/rtr"


def test_co_rtr_05_export_has_every_rtr_opened_and_formula_safe(world: World) -> None:
    bank = f"Example Bank {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        for vendor, text in (("=HYPERLINK(1)", "@SUM(A1)"), ("Apex Staffing", "Signed for SRE.")):
            made = client.post(
                URL,
                json={
                    "vendor": vendor,
                    "end_client": bank,
                    "title": f"SRE {vendor}",
                    "rtr_text": text,
                    "rate_per_hour": "70.00",
                    "tax_term": "c2c",
                },
                headers={"Idempotency-Key": str(uuid7())},
            )
            assert made.status_code == 201, made.text
        exported = client.get(f"{URL}/export.csv")
    with signed_in_client("meera@example.com") as meera:
        other = meera.get(f"{URL}/export.csv").text
    assert exported.headers["content-type"].startswith("text/csv")
    assert exported.headers["cache-control"] == "no-store"
    assert exported.text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(exported.text.lstrip("﻿"))))
    header, mine = rows[0], [r for r in rows[1:] if r[2] == bank]
    assert header[:4] == ["Vendor", "Prime vendor", "End client", "Job title"]
    by_vendor = {r[0]: dict(zip(header, r, strict=True)) for r in mine}
    assert set(by_vendor) == {"'=HYPERLINK(1)", "Apex Staffing"}
    assert by_vendor["'=HYPERLINK(1)"]["RTR text"] == "'@SUM(A1)"
    assert by_vendor["Apex Staffing"]["RTR text"] == "Signed for SRE."
    assert by_vendor["Apex Staffing"]["Rate per hour"] == "70.00"
    assert by_vendor["Apex Staffing"]["Status"] == "Active"
    assert bank not in other


def test_co_ven_07_check_warns_about_an_avoided_vendor_but_logging_still_works(
    world: World,
) -> None:
    vendor = f"Shady Vendor {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        client.post(
            "/api/v1/network/vendors",
            json={"name": vendor, "avoid": True, "avoid_reason": "Asked for a fee."},
        )
        checked = client.post(f"{URL}/check", json={"vendor": f"{vendor} LLC", "title": "SRE"})
        logged = client.post(
            URL, json={"vendor": vendor, "title": "SRE"}, headers={"Idempotency-Key": str(uuid7())}
        )
    with signed_in_client("meera@example.com") as meera:
        hers = meera.post(f"{URL}/check", json={"vendor": vendor, "title": "SRE"}).json()
    assert (checked.json()["vendor_avoided"], checked.json()["avoid_reason"]) == (
        True,
        "Asked for a fee.",
    )
    assert checked.json()["blocked"] is False
    assert logged.status_code == 201
    assert hers["vendor_avoided"] is False  # Ravi's notes never reach Meera

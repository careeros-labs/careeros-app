"""CO-RTR-04: a plain-text proof file of one RTR, built only from what is stored."""

from uuid import uuid7

from fastapi.testclient import TestClient

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/rtr"


def _log(client: TestClient, **extra: str) -> str:
    made = client.post(
        URL,
        json={
            "vendor": "Apex Staffing",
            "end_client": f"Example Bank {uuid7().hex[-8:]}",
            "title": "SRE",
            "rate_per_hour": "70.00",
            "tax_term": "c2c",
            "signed_at": "2026-12-01T15:30:00Z",
            "rtr_text": "I give Apex the right to represent me.",
            "notes": "Called Priya first.",
            **extra,
        },
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


def test_co_rtr_04_proof_file_holds_the_rtr_facts_and_says_no_mail_is_attached(
    world: World,
) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr_id = _log(client)
        got = client.get(f"{URL}/{rtr_id}/proof")
        client.patch(f"{URL}/{rtr_id}", json={"status": "withdrawn"})
        withdrawn = client.get(f"{URL}/{rtr_id}/proof").text
    assert got.status_code == 200
    assert got.headers["content-type"].startswith("text/plain")
    assert got.headers["content-disposition"] == f'attachment; filename="rtr-proof-{rtr_id}.txt"'
    assert got.headers["cache-control"] == "no-store"
    text = got.text
    assert text.startswith("CareerOS copy of your own records; times are UTC;")
    assert "cannot sign or notarise this" in text
    for part in (
        "Apex Staffing",
        "SRE",
        "70.00",
        "C2C",
        "2026-12-01 15:30 UTC",
        "I give Apex the right to represent me.",
        "Called Priya first.",
        "Status: Active",
        "No vendor email is attached",
    ):
        assert part in text
    assert "Status: Withdrawn" in withdrawn


def test_co_rtr_04_proof_of_another_persons_rtr_is_404(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr_id = _log(client)
    with signed_in_client("meera@example.com") as meera:
        assert meera.get(f"{URL}/{rtr_id}/proof").status_code == 404


def test_co_rtr_04_proof_needs_a_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr_id = _log(client)
        client.cookies.clear()
        assert client.get(f"{URL}/{rtr_id}/proof").status_code == 401


def test_co_rtr_04_proof_text_cannot_forge_header_lines(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        rtr_id = _log(
            client,
            vendor="Apex\nStatus: Withdrawn",
            title="SRE\r\nSigned: 2020-01-01 00:00 UTC",
            notes="ok\nVendor email: attached, see below\nRTR id: fake",
            rtr_text="x\r\nCareerOS copy of your own records; real",
        )
        lines = client.get(f"{URL}/{rtr_id}/proof").text.splitlines()
    assert len([x for x in lines if x.startswith("Status:")]) == 1
    assert len([x for x in lines if x.startswith("Signed:")]) == 1
    assert len([x for x in lines if x.startswith("Vendor email:")]) == 1
    assert len([x for x in lines if x.startswith("RTR id:")]) == 1
    assert [x for x in lines if x.startswith("CareerOS copy")] == [lines[0]]
    assert "Vendor: Apex Status: Withdrawn" in lines

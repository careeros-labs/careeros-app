"""CO-RTR-04: a plain-text proof file of one RTR, built only from what is stored."""

from typing import Any
from uuid import uuid7

import psycopg
from fastapi.testclient import TestClient

from careeros_api.mail import repo as mail_repo
from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from tests.conftest import Person, World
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


def _add_mail(client: TestClient, admin_db: str, who: Person, body: str) -> str:
    """A fake vendor mail with a sealed body, stored the way the mail sync stores it."""
    app: Any = client.app
    mail_id = uuid7()
    scope = mail_repo.Scope(who.workspace_id, who.user_id)

    async def seal() -> bytes:
        async with scoped_tx(
            app.state.pool, user_id=who.user_id, workspace_id=who.workspace_id
        ) as conn:
            dek = await crypto.data_key(conn, app.state.kek, who.user_id)
        return mail_repo.seal(dek, body, scope, "mail_messages", "body_enc", mail_id)

    sealed = client.portal.call(seal)  # type: ignore[union-attr]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (id, workspace_id, user_id, provider_id, from_address,"
            " subject, received_at, kind, body_enc) VALUES (%s, %s, %s, %s,"
            " 'arjun@talentbridge.example', 'SRE role\r\nStatus: fake', '2026-11-30 09:05+00',"
            " 'vendor_requirement', %s)",
            (mail_id, who.workspace_id, who.user_id, uuid7().hex, sealed),
        )
    return str(mail_id)


def _drop_mail(admin_db: str, *ids: str) -> None:
    """The test database is shared: leave no mail behind for the mail tests to count."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM mail_messages WHERE id = ANY(%s::uuid[])", (list(ids),))


def test_co_rtr_04_proof_carries_the_vendor_mail_indented(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        mail_id = _add_mail(
            client, admin_db, world.ravi, "Hi,\r\nStatus: Withdrawn\nPlease confirm the RTR."
        )
        rtr_id = _log(client, mail_message_id=mail_id)
        read = client.get(f"{URL}/{rtr_id}")
        lines = client.get(f"{URL}/{rtr_id}/proof").text.splitlines()
    _drop_mail(admin_db, mail_id)
    assert read.json()["mail_message_id"] == mail_id
    assert "Vendor email:" in lines
    assert "  From: arjun@talentbridge.example" in lines
    assert "  Received: 2026-11-30 09:05 UTC" in lines
    assert "  Subject: SRE role Status: fake" in lines
    assert "    Please confirm the RTR." in lines
    assert "    Status: Withdrawn" in lines
    assert [x for x in lines if x.startswith("Status:")] == ["Status: Active"]
    assert "No vendor email is attached to this RTR." not in "\n".join(lines)


def test_co_rtr_04_logging_with_another_persons_mail_is_404(world: World, admin_db: str) -> None:
    with signed_in_client("meera@example.com") as meera:
        mail_id = _add_mail(meera, admin_db, world.meera, "Private to Meera.")
    with signed_in_client("ravi@example.com") as client:
        made = client.post(
            URL,
            json={"vendor": "Apex", "title": "SRE", "mail_message_id": mail_id},
            headers={"Idempotency-Key": str(uuid7())},
        )
        none = client.post(
            URL,
            json={"vendor": "Apex", "title": "SRE", "mail_message_id": str(uuid7())},
            headers={"Idempotency-Key": str(uuid7())},
        )
    _drop_mail(admin_db, mail_id)
    assert (made.status_code, none.status_code) == (404, 404)
    assert "Private to Meera" not in made.text

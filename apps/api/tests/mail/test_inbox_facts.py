"""What the Inbox needs from a kept mail: the sender's own display name (never guessed), the deal
facts with their own lines (CO-MAIL-12), and a Done kept in CareerOS only, so it works on every
device while Gmail stays read-only (research/notes/compare/inbox.md row 9: "our app is the place
to look"). Gmail is the fake from test_mail_sync; every mail and person is made up."""

import psycopg
import pytest
from alembic import command
from alembic.script import ScriptDirectory
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.mail.test_mail_inbox import (  # noqa: F401 (fixtures)
    CATEGORY_MAILS,
    connected,
    fake_google,
    gmail,
    inbox,
    mail,
)
from tests.mail.test_mail_sync import FakeGmail, run_sync
from tests.mailjobs.mails import requirement
from tests.platform.test_blind_migration_checks import fresh_database
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

ANITA = "Anita Rao <anita@nexora.example>"


async def test_inbox_shows_the_senders_own_name_and_never_guesses_one(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(requirement(ANITA, "block"))
    gmail.add(
        mail(
            "no-reply@us.greenhouse-mail.io",
            "Thank you for applying to Juniper Transit",
            "Thank you for applying to the Data Engineer role. We will review your application.",
        )
    )
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        names = {item["from_address"]: item["from_name"] for item in inbox(client)}
    assert names == {"anita@nexora.example": "Anita Rao", "no-reply@us.greenhouse-mail.io": None}


async def test_inbox_a_requirement_opens_with_its_deal_facts_and_their_own_lines(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(requirement(ANITA, "block"))
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        (item,) = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()
    facts = {f["name"]: f for f in detail["deal_facts"]}
    assert facts["location"]["quote"] == "Location: Charlotte, NC (Hybrid)"
    assert facts["rate"]["value"] == "$65/hr C2C"
    assert {f["certainty"] for f in detail["deal_facts"]} == {"fairly_sure"}
    assert all(f["quote"] in detail["body"] for f in detail["deal_facts"])


async def test_inbox_done_hides_a_mail_in_careeros_only_and_undo_brings_it_back(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    asked_gmail = len(gmail.calls)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        (offer,) = inbox(client)
        url = f"/api/v1/mail/messages/{offer['id']}/done"
        done = client.put(url)
        hidden = inbox(client)
        shown = inbox(client, include_done="true")
        undone = client.delete(url)
        back = inbox(client)
        no_csrf = client.put(url, headers={"X-CSRF-Token": ""})
    assert done.status_code == 200, done.text
    assert done.json()["done_at"] is not None
    assert hidden == []
    assert [m["id"] for m in shown] == [offer["id"]]
    assert undone.json()["done_at"] is None
    assert [m["id"] for m in back] == [offer["id"]]
    assert no_csrf.status_code == 403
    assert len(gmail.calls) == asked_gmail  # Gmail was never asked to change anything


async def test_inbox_done_on_another_persons_mail_is_not_found(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as ravi:
        (offer,) = inbox(ravi)
    with signed_in_client("meera@example.com") as meera:
        other = meera.put(f"/api/v1/mail/messages/{offer['id']}/done")
    assert other.status_code == 404


def test_inbox_the_migration_copies_a_vendor_mails_sender_name_it_already_had() -> None:
    """Both tables force row security, so a blind copy would find nothing (0187)."""
    with fresh_database() as (cfg, url):
        before = ScriptDirectory.from_config(cfg).get_revision("0187").down_revision
        assert isinstance(before, str)
        command.upgrade(cfg, before)
        with psycopg.connect(url, autocommit=True) as conn:
            ws = conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('personal', 'M') RETURNING id"
            ).fetchone()
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES ('m@example.com', 'M') RETURNING id"
            ).fetchone()
            assert ws is not None
            assert user is not None
            job = conn.execute(
                "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
                " content_hash, first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
                " VALUES ('mail', 'j1', '', 'Java Developer', '', '{}', '\\x00', now(), now(),"
                " %s, %s) RETURNING id",
                (ws[0], user[0]),
            ).fetchone()
            assert job is not None
            for provider, name in (("p-vendor", "Anita Rao"), ("p-other", None)):
                conn.execute(
                    "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                    " subject, received_at, kind) VALUES (%s, %s, %s, 'a@nexora.example', 'S',"
                    " now(), 'vendor_requirement')",
                    (ws[0], user[0], provider),
                )
                if name:
                    conn.execute(
                        "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id,"
                        " kind, sender_name, sender_email, arrived_at)"
                        " VALUES (%s, %s, %s, %s, 'vendor_requirement', %s, 'a@nexora.example',"
                        " now())",
                        (job[0], provider, ws[0], user[0], name),
                    )
        command.upgrade(cfg, "0187")
        with psycopg.connect(url, autocommit=True) as conn:
            rows = conn.execute("SELECT provider_id, from_name FROM mail_messages").fetchall()
            names: dict[str, str | None] = dict(rows)
    assert names == {"p-vendor": "Anita Rao", "p-other": None}

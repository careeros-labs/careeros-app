"""Contact support, the team's side (CO-HELP-03 v1): founders' commands that list tickets, show one
and answer it by email. Every look is written to the legal log first. Fictional people only."""

from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api import worker_main
from careeros_api.platform.mail import MemoryMailer
from tests.conftest import World
from tests.platform.test_legal_log import me, use_founder_settings
from tests.support.client import signed_in_client
from tests.support_tickets.test_tickets import URL, fresh_email, question

pytestmark = pytest.mark.anyio


def ask(client: TestClient, text: str) -> Any:
    made = client.post(URL, json=question(text))
    assert made.status_code == 201, made.text
    return made.json()


def logged(admin_db: str, action: str, ticket_id: str | None) -> list[tuple[Any, ...]]:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT actor_kind, object_type, workspace_id, result FROM legal.legal_log"
            " WHERE action = %s AND object_id IS NOT DISTINCT FROM %s",
            (action, ticket_id),
        ).fetchall()


async def test_co_help_03_the_list_shows_ids_and_states_never_the_text(
    world: World,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = f"Zq list question {uuid7().hex[-8:]}"
    with signed_in_client(fresh_email()) as client:
        made = ask(client, text)
    use_founder_settings(monkeypatch)
    before = len(logged(admin_db, "support.list", None))
    await worker_main.run_support_tickets()
    printed = capsys.readouterr().out
    assert made["id"] in printed
    assert "open" in printed
    assert text not in printed
    assert len(logged(admin_db, "support.list", None)) == before + 1


async def test_co_adm_04_showing_a_ticket_is_logged_first(
    world: World,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = f"Zq show question {uuid7().hex[-8:]}"
    with signed_in_client(fresh_email()) as client:
        made = ask(client, text)
        _, workspace_id = me(client)
    use_founder_settings(monkeypatch)
    await worker_main.run_support_ticket(UUID(made["id"]))
    printed = capsys.readouterr().out
    assert text in printed
    assert logged(admin_db, "support.read", made["id"]) == [
        ("staff", "support_ticket", workspace_id, "ok")
    ]


async def test_co_help_03_a_team_reply_reaches_only_that_person_by_email_and_on_the_ticket(
    world: World, admin_db: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        made = ask(client, "My alerts stopped.")
    with signed_in_client(fresh_email()) as other:
        ask(other, "Another question")
    answer = tmp_path / "answer.txt"
    answer.write_text("We fixed your alert; it sends again tomorrow.\n")
    use_founder_settings(monkeypatch)
    mailer = MemoryMailer()
    await worker_main.run_support_reply(UUID(made["id"]), answer, False, mailer)
    with signed_in_client(email) as client:
        shown = client.get(f"{URL}/{made['id']}").json()
    assert [m.to for m in mailer.sent] == [email]
    assert "We fixed your alert" in mailer.sent[0].body
    assert f"/settings/support/{made['id']}" in mailer.sent[0].body
    assert shown["state"] == "waiting_on_user"
    assert [(r["from_team"], r["body"]) for r in shown["replies"]] == [
        (True, "We fixed your alert; it sends again tomorrow.")
    ]
    assert len(logged(admin_db, "support.reply", made["id"])) == 1


async def test_co_help_03_the_team_can_close_a_ticket_with_its_reply(
    world: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        made = ask(client, "How do I export?")
    answer = tmp_path / "answer.txt"
    answer.write_text("Settings, then Download everything.")
    use_founder_settings(monkeypatch)
    await worker_main.run_support_reply(UUID(made["id"]), answer, True, MemoryMailer())
    with signed_in_client(email) as client:
        assert client.get(f"{URL}/{made['id']}").json()["state"] == "solved"


async def test_co_help_03_an_unknown_ticket_sends_nothing(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    answer = tmp_path / "answer.txt"
    answer.write_text("Hello")
    use_founder_settings(monkeypatch)
    mailer = MemoryMailer()
    await worker_main.run_support_reply(uuid7(), answer, False, mailer)
    await worker_main.run_support_ticket(uuid7())
    assert mailer.sent == []
    assert capsys.readouterr().out.count("No such ticket.") == 2


async def test_co_help_03_the_persons_text_can_never_steer_the_founders_terminal(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with signed_in_client(fresh_email()) as client:
        made = ask(client, "Title\x1b]0;x\x07 and\r a \x9b2J bell\x07 here")
        client.post(f"{URL}/{made['id']}/replies", json={"body": "More\x1b[2J text"})
    use_founder_settings(monkeypatch)
    await worker_main.run_support_ticket(UUID(made["id"]))
    await worker_main.run_support_tickets()
    printed = capsys.readouterr().out
    assert not [c for c in printed if c not in "\n\t" and (c < " " or "\x7f" <= c <= "\x9f")]
    assert "Title]0;x and a 2J bell here" in printed
    assert "More[2J text" in printed

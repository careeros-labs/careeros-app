"""Contact support, the person's side (CO-HELP-03 v1): a question becomes a ticket only its person
sees; they can add to it; it goes out in the export and never into the logs. Fictional people."""

import json
import logging
from datetime import UTC, datetime
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.account.test_export_coverage import KEK
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

URL = "/api/v1/support/tickets"
CALLS = [
    ("GET", URL, None),
    ("POST", URL, {"question": "Where is my resume?"}),
    ("GET", f"{URL}/{uuid7()}", None),
    ("POST", f"{URL}/{uuid7()}/replies", {"body": "Any news?"}),
]


def fresh_email() -> str:
    return f"support-{uuid7().hex[-10:]}@example.com"


def question(text: str = "My saved search sends no email.", **more: object) -> dict[str, object]:
    return {"question": text} | more


@pytest.mark.parametrize(("method", "url", "body"), CALLS)
def test_co_help_03_support_needs_sign_in(
    world: World, method: str, url: str, body: dict[str, object] | None
) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.request(method, url, json=body)
    assert response.status_code == 401


def test_co_help_03_a_question_becomes_an_open_ticket_with_what_you_attached(world: World) -> None:
    record = str(uuid7())
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=question(page="/applications", record_ids=[record]))
        listed = client.get(URL).json()["items"]
        shown = client.get(f"{URL}/{made.json()['id']}").json()
    assert made.status_code == 201, made.text
    assert made.json()["state"] == "open"
    assert [t["id"] for t in listed] == [made.json()["id"]]
    assert shown["question"] == "My saved search sends no email."
    assert (shown["page"], shown["record_ids"], shown["replies"]) == ("/applications", [record], [])


def test_co_help_03_your_reply_puts_the_ticket_back_with_the_team(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=question()).json()
        added = client.post(f"{URL}/{made['id']}/replies", json={"body": "It still sends none."})
        shown = client.get(f"{URL}/{made['id']}").json()
    assert added.status_code == 201, added.text
    assert shown["state"] == "waiting_on_team"
    assert [(r["from_team"], r["body"]) for r in shown["replies"]] == [
        (False, "It still sends none.")
    ]


def test_co_help_03_newest_ticket_first_in_pages(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        ids = [client.post(URL, json=question(f"Question {n}")).json()["id"] for n in range(3)]
        first = client.get(URL, params={"limit": 2}).json()
        rest = client.get(URL, params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert [t["id"] for t in first["items"] + rest["items"]] == ids[::-1]
    assert rest["next_cursor"] is None


@pytest.mark.parametrize(
    "body",
    [
        question(""),
        question("x" * 5001),
        question("My SSN is 123-45-6789"),
        question(page="https://evil.example.com"),
        question(record_ids=[str(uuid7()) for _ in range(11)]),
        question(extra=True),
    ],
)
def test_co_help_03_a_question_is_checked(world: World, body: dict[str, object]) -> None:
    with signed_in_client(fresh_email()) as client:
        response = client.post(URL, json=body)
    assert response.status_code == 422


def test_h7_another_person_never_sees_or_answers_your_ticket(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json=question()).json()
    with signed_in_client("meera@example.com") as meera:
        hers = [t["id"] for t in meera.get(URL).json()["items"]]
        shown = meera.get(f"{URL}/{made['id']}")
        replied = meera.post(f"{URL}/{made['id']}/replies", json={"body": "Hello"})
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"{URL}/{made['id']}").json()
    assert made["id"] not in hers
    assert (shown.status_code, replied.status_code) == (404, 404)
    assert still["replies"] == []


def test_co_help_03_the_app_can_never_write_a_team_reply(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json=question()).json()
    with (
        psycopg.connect(as_role("careeros_app")) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute(
            "INSERT INTO support_ticket_replies (ticket_id, workspace_id, user_id, body, from_team)"
            " VALUES (%s, %s, %s, 'Solved', true)",
            (made["id"], world.ravi.workspace_id, world.ravi.user_id),
        )


def test_co_help_03_ticket_text_never_reaches_the_logs(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    secret = f"Zq private words {uuid7().hex[-8:]}"
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=question(secret)).json()
        client.post(f"{URL}/{made['id']}/replies", json={"body": secret})
        client.get(f"{URL}/{made['id']}")
    assert secret not in caplog.text


@pytest.mark.anyio
async def test_co_port_03_export_holds_your_tickets_and_replies(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    text = f"Zq export question {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        made = client.post(URL, json=question(text)).json()
        client.post(f"{URL}/{made['id']}/replies", json={"body": "One more thing"})
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    mine = [t for t in data["support_tickets"] if t["question"] == text]
    assert [r["body"] for r in mine[0]["replies"]] == ["One more thing"]


@pytest.mark.anyio
async def test_h7_a_reply_can_never_hang_on_another_persons_ticket(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json=question()).json()
    meera = world.meera
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
            await c.execute(
                "INSERT INTO support_ticket_replies (ticket_id, workspace_id, user_id, body)"
                " VALUES (%s, %s, %s, 'Hello')",
                (made["id"], meera.workspace_id, meera.user_id),
            )

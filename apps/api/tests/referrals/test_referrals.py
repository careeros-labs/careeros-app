"""Referral ledger: who the user asked for a referral, to what, when, and what came of it."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio
ASK = {"company": "Example Bank", "asked_on": "2026-12-01", "note": "Asked on LinkedIn."}


def new_email() -> str:
    return f"ref-{uuid7().hex[-10:]}@example.com"


def contact(client: TestClient, name: str = "Priya") -> dict[str, Any]:
    made = client.post("/api/v1/contacts", json={"name": name, "role": "referral"})
    assert made.status_code == 201, made.text
    body: dict[str, Any] = made.json()
    return body


def ask(client: TestClient, contact_id: str, **changes: Any) -> dict[str, Any]:
    made = client.post(f"/api/v1/contacts/{contact_id}/referrals", json={**ASK, **changes})
    assert made.status_code == 201, made.text
    body: dict[str, Any] = made.json()
    return body


async def test_co_con_05_a_referral_ask_is_recorded_and_moves_on(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(new_email()) as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        priya = contact(client)
        made = ask(client, priya["id"], company=None, application_id=app["id"])
        path = f"/api/v1/referrals/{made['id']}"
        agreed = client.patch(
            path,
            json={"status": "submitted", "thank_you_on": "2026-12-05"},
            headers={"If-Match": '"1"'},
        )
        stale = client.patch(path, json={"status": "declined"}, headers={"If-Match": '"1"'})
        thanked = client.patch(path, json={"thanked": True}, headers={"If-Match": '"2"'})
        mine = client.get("/api/v1/referrals", params={"contact_id": priya["id"]}).json()["items"]
    assert made["status"] == "asked"
    assert (made["contact"]["id"], made["contact"]["name"]) == (priya["id"], "Priya")
    assert made["application"]["job"]["title"] == app["job"]["title"]
    assert agreed.status_code == 200, agreed.text
    assert agreed.headers["etag"] == '"2"'
    assert (agreed.json()["status"], agreed.json()["thank_you_on"]) == ("submitted", "2026-12-05")
    assert stale.status_code == 409
    assert thanked.json()["thanked_at"] is not None
    assert [r["id"] for r in mine] == [made["id"]]


def test_co_con_05_the_open_list_holds_waiting_asks_and_thank_yous_due(world: World) -> None:
    with signed_in_client(new_email()) as client:
        priya, sam = contact(client, "Priya"), contact(client, "Sam")
        waiting = ask(client, priya["id"], asked_on="2026-12-02")
        thank = ask(client, sam["id"], status="submitted", thank_you_on="2026-12-06")
        done = ask(client, sam["id"], status="declined")
        thanked = ask(client, priya["id"], status="submitted", thank_you_on="2026-12-01")
        client.patch(
            f"/api/v1/referrals/{thanked['id']}", json={"thanked": True}, headers={"If-Match": "1"}
        )
        open_ones = client.get("/api/v1/referrals", params={"open": "true"}).json()["items"]
        every = client.get("/api/v1/referrals").json()["items"]
    assert [r["id"] for r in open_ones] == [waiting["id"], thank["id"]]  # newest ask first
    assert {r["id"] for r in every} == {waiting["id"], thank["id"], done["id"], thanked["id"]}


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"company": None}, "company"),  # neither an application nor a company
        ({"status": "maybe"}, "status"),
        ({"note": "x" * 2001}, "note"),
        ({"company": "x" * 161}, "company"),
        ({"asked_on": "yesterday"}, "asked_on"),
        ({"application_id": "0193b0a0-0000-7000-8000-0000000000ff"}, "application_id"),
    ],
)
def test_co_con_05_bad_asks_are_refused(world: World, changes: dict[str, Any], field: str) -> None:
    with signed_in_client(new_email()) as client:
        priya = contact(client)
        response = client.post(f"/api/v1/contacts/{priya['id']}/referrals", json={**ASK, **changes})
    assert response.status_code == 422, response.text
    assert field in str(response.json()["error"]["details"])


def test_h7_another_workspace_never_sees_or_changes_referrals(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        priya = contact(ravi)
        made = ask(ravi, priya["id"])
    with signed_in_client("meera@example.com") as meera:
        answers = [
            meera.post(f"/api/v1/contacts/{priya['id']}/referrals", json=ASK),
            meera.patch(
                f"/api/v1/referrals/{made['id']}",
                json={"status": "agreed"},
                headers={"If-Match": "1"},
            ),
            meera.get("/api/v1/referrals", params={"contact_id": priya["id"]}),
        ]
        listed = meera.get("/api/v1/referrals").json()["items"]
    assert [a.status_code for a in answers] == [404] * 3
    assert made["id"] not in [r["id"] for r in listed]


def test_h8_referral_text_is_sealed_and_goes_with_the_contact(world: World, admin_db: str) -> None:
    with signed_in_client(new_email()) as client:
        priya = contact(client)
        made = ask(client, priya["id"], company="Quillby Bank", note="Quillby note")
        with psycopg.connect(admin_db) as conn:
            row = conn.execute(
                "SELECT r::text FROM referral_asks r WHERE id = %s", (made["id"],)
            ).fetchone()
        client.delete(f"/api/v1/contacts/{priya['id']}", headers={"If-Match": "1"})
    assert row is not None
    assert "quillby" not in row[0].lower()
    with psycopg.connect(admin_db) as conn:
        left = conn.execute("SELECT count(*) FROM referral_asks WHERE id = %s", (made["id"],))
        assert left.fetchone() == (0,)


def test_co_con_05_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get("/api/v1/referrals")
    assert response.status_code == 401

"""Call desk: calls with a contact, what the user told them, promises, and the briefing."""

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

CALL = {
    "called_at": "2026-12-08T10:00:00-06:00",
    "notes": "End client is Example Bank. Two rounds.",
    "told_rate": "$70/hr C2C",
    "told_availability": "2 weeks notice",
    "rtr_given": True,
    "promises": [
        {"who_owes": "them", "text": "Send the RTR form", "due_on": "2026-12-10"},
        {"who_owes": "me", "text": "Send my updated resume", "due_on": None},
    ],
}


def contact(client: TestClient, **changes: Any) -> dict[str, Any]:
    made = client.post("/api/v1/contacts", json={"name": "Priya", "role": "vendor_rep", **changes})
    assert made.status_code == 201, made.text
    body: dict[str, Any] = made.json()
    return body


def log(client: TestClient, contact_id: str, **changes: Any) -> dict[str, Any]:
    made = client.post(f"/api/v1/contacts/{contact_id}/calls", json={**CALL, **changes})
    assert made.status_code == 201, made.text
    body: dict[str, Any] = made.json()
    return body


def briefing(client: TestClient, contact_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/contacts/{contact_id}/briefing")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_co_con_03_a_logged_call_fills_the_briefing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        person = contact(client)
        call = log(client, person["id"], application_ids=[app["id"]])
        listed = client.get(f"/api/v1/contacts/{person['id']}/calls").json()["items"]
        brief = briefing(client, person["id"])
    assert call["told_rate"] == "$70/hr C2C"
    assert call["rtr_given"] is True
    assert [a["application_id"] for a in call["applications"]] == [app["id"]]
    assert [p["text"] for p in call["promises"]] == ["Send the RTR form", "Send my updated resume"]
    assert [c["id"] for c in listed] == [call["id"]]
    assert brief["last_call"]["notes"] == CALL["notes"]
    assert brief["told"]["rate"] == {
        "value": "$70/hr C2C",
        "called_at": call["called_at"],
        "before": None,
    }
    assert brief["told"]["availability"]["value"] == "2 weeks notice"
    assert [p["who_owes"] for p in brief["open_promises"]] == ["them", "me"]
    assert [(a["id"], a["stage"]) for a in brief["applications"]] == [(app["id"], "saved")]


def test_co_con_03_the_briefing_warns_when_the_rate_changed(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        log(client, person["id"], called_at="2026-12-01T10:00:00Z", told_rate="$65/hr C2C")
        log(client, person["id"], called_at="2026-12-08T10:00:00Z", told_rate="$70/hr C2C")
        # an older call logged later does not change what was said last
        log(client, person["id"], called_at="2026-11-20T10:00:00Z", told_rate="$60/hr C2C")
        brief = briefing(client, person["id"])
    assert brief["told"]["rate"]["value"] == "$70/hr C2C"
    assert brief["told"]["rate"]["before"] == "$65/hr C2C"


def test_co_con_03_a_promise_is_marked_done_once(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        promise = log(client, person["id"])["promises"][0]
        path = f"/api/v1/promises/{promise['id']}"
        done = client.patch(path, json={"done": True}, headers={"If-Match": '"1"'})
        stale = client.patch(path, json={"done": False}, headers={"If-Match": '"1"'})
        brief = briefing(client, person["id"])
    assert done.status_code == 200, done.text
    assert done.json()["done_at"] is not None
    assert done.headers["etag"] == '"2"'
    assert stale.status_code == 409
    assert [p["text"] for p in brief["open_promises"]] == ["Send my updated resume"]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"called_at": "2026-12-08T10:00:00"}, "called_at"),  # whose 10 am?
        ({"told_rate": "x" * 61}, "told_rate"),
        ({"notes": "x" * 5001}, "notes"),
        ({"rtr_given": "maybe"}, "rtr_given"),
        ({"promises": [{"who_owes": "nobody", "text": "x"}]}, "who_owes"),
        ({"promises": [{"who_owes": "me", "text": " "}]}, "text"),
        ({"promises": [{"who_owes": "me", "text": "x" * 301}]}, "text"),
        ({"promises": [{"who_owes": "me", "text": "x"}] * 11}, "promises"),
        ({"application_ids": ["0193b0a0-0000-7000-8000-0000000000ff"]}, "application_ids"),
    ],
)
def test_co_con_03_bad_calls_are_refused(world: World, changes: dict[str, Any], field: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        response = client.post(f"/api/v1/contacts/{person['id']}/calls", json={**CALL, **changes})
        listed = client.get(f"/api/v1/contacts/{person['id']}/calls").json()["items"]
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert field in str(response.json()["error"]["details"])
    assert listed == []


def test_co_con_03_removing_a_call_removes_its_promises(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        call = log(client, person["id"])
        stale = client.delete(f"/api/v1/calls/{call['id']}", headers={"If-Match": '"2"'})
        removed = client.delete(f"/api/v1/calls/{call['id']}", headers={"If-Match": '"1"'})
        brief = briefing(client, person["id"])
    assert (stale.status_code, removed.status_code) == (409, 204)
    assert brief["open_promises"] == []
    assert brief["last_call"] is None
    assert brief["told"] == {"rate": None, "availability": None}


def test_co_con_03_calls_go_with_their_contact(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        call = log(client, person["id"])
        client.delete(f"/api/v1/contacts/{person['id']}", headers={"If-Match": '"1"'})
    with psycopg.connect(admin_db) as conn:
        left = conn.execute("SELECT count(*) FROM calls WHERE id = %s", (call["id"],)).fetchone()
        promises = conn.execute(
            "SELECT count(*) FROM promises WHERE call_id = %s", (call["id"],)
        ).fetchone()
    assert (left, promises) == ((0,), (0,))


def test_h7_another_workspace_never_sees_or_changes_calls(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        person = contact(ravi)
        call = log(ravi, person["id"])
    promise = call["promises"][0]
    with signed_in_client("meera@example.com") as meera:
        answers = [
            meera.post(f"/api/v1/contacts/{person['id']}/calls", json=CALL),
            meera.get(f"/api/v1/contacts/{person['id']}/calls"),
            meera.get(f"/api/v1/contacts/{person['id']}/briefing"),
            meera.delete(f"/api/v1/calls/{call['id']}", headers={"If-Match": "1"}),
            meera.patch(
                f"/api/v1/promises/{promise['id']}", json={"done": True}, headers={"If-Match": "1"}
            ),
        ]
    assert [a.status_code for a in answers] == [404] * 5
    with signed_in_client("ravi@example.com") as ravi:
        brief = briefing(ravi, person["id"])
    assert len(brief["open_promises"]) == 2


def test_h8_call_notes_and_promises_are_sealed_at_rest(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        person = contact(client)
        call = log(
            client,
            person["id"],
            notes="Quillby asked",
            told_rate="Quillby rate",
            promises=[{"who_owes": "me", "text": "Quillby promise"}],
        )
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT c::text FROM calls c WHERE id = %s"
            " UNION ALL SELECT p::text FROM promises p WHERE call_id = %s",
            (call["id"], call["id"]),
        ).fetchall()
    assert len(rows) == 2
    assert all("quillby" not in row[0].lower() for row in rows)


def test_co_con_03_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get("/api/v1/contacts/0193b0a0-0000-7000-8000-0000000000ff/briefing")
    assert response.status_code == 401


def test_co_con_03_a_backdated_call_after_100_others_comes_back(world: World) -> None:
    with signed_in_client(f"calls-{uuid7().hex[-10:]}@example.com") as client:
        person = contact(client)
        old = log(
            client,
            person["id"],
            called_at="2025-01-01T10:00:00Z",
            promises=[{"who_owes": "them", "text": "Old promise"}],
        )
        for day in range(1, 101):
            log(
                client,
                person["id"],
                called_at=f"2026-0{1 + day % 9}-1{day % 9}T10:{day % 60:02d}:00Z",
                promises=[],
            )
        backdated = client.post(
            f"/api/v1/contacts/{person['id']}/calls",
            json={**CALL, "called_at": "2024-06-01T10:00:00Z", "promises": []},
        )
        brief = briefing(client, person["id"])
    assert backdated.status_code == 201, backdated.text
    assert backdated.json()["called_at"].startswith("2024-06-01")
    # The open promise on a call older than the newest 100 still shows.
    assert [p["text"] for p in brief["open_promises"]] == ["Old promise"]
    assert old["promises"][0]["id"] == brief["open_promises"][0]["id"]


def test_co_con_03_the_same_idempotency_key_logs_one_call(world: World) -> None:
    with signed_in_client(f"calls-{uuid7().hex[-10:]}@example.com") as client:
        person = contact(client)
        path = f"/api/v1/contacts/{person['id']}/calls"
        key = {"Idempotency-Key": str(uuid7())}
        first = client.post(path, json=CALL, headers=key)
        again = client.post(path, json=CALL, headers=key)
        other = client.post(path, json={**CALL, "told_rate": "$80/hr C2C"}, headers=key)
        listed = client.get(path).json()["items"]
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.headers["idempotent-replayed"] == "true"
    assert again.json()["id"] == first.json()["id"]
    assert other.status_code == 422
    assert other.json()["error"]["code"] == "idempotency_key_reused"
    assert len(listed) == 1


async def test_co_con_03_the_same_application_twice_is_refused(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        person = contact(client)
        twice = client.post(
            f"/api/v1/contacts/{person['id']}/calls",
            json={**CALL, "application_ids": [app["id"], app["id"]]},
        )
    assert twice.status_code == 422, twice.text
    assert "application_ids" in str(twice.json()["error"]["details"])

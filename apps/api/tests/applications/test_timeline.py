"""The timeline of one application: stage changes, notes, follow-ups, replies, snoozes, rounds."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def saved(client: TestClient, marker: str) -> dict[str, Any]:
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    body: dict[str, Any] = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
    return body


def tomorrow() -> str:
    return (datetime.now(UTC).date() + timedelta(days=1)).isoformat()


async def test_co_trk_01_the_timeline_lists_every_kind_of_row_newest_first(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = saved(client, marker)
        path = f"/api/v1/applications/{app['id']}"
        client.patch(path, json={"stage": "applied"}, headers={"If-Match": '"1"'})
        note = client.post(f"{path}/events", json={"type": "note", "note": "Sent to Priya."})
        client.post(f"{path}/events", json={"type": "follow_up_sent"})
        client.post(f"{path}/events", json={"type": "follow_up_snoozed", "remind_on": tomorrow()})
        client.post(f"{path}/events", json={"type": "reply_received", "note": "Asked for rate."})
        round_ = client.post(
            f"{path}/rounds",
            json={
                "round_type": "vendor_screen",
                "starts_at": "2027-03-16T10:00:00-05:00",
                "other_tz": "America/Chicago",
            },
        ).json()
        items = client.get(f"{path}/timeline").json()["items"]
        stage_after = client.get(path).json()["stage"]
    assert note.status_code == 201, note.text
    assert note.json()["note"] == "Sent to Priya."
    assert [i["type"] for i in items] == [
        "round_added",
        "reply_received",
        "follow_up_snoozed",
        "follow_up_sent",
        "note",
        "stage_changed",
        "stage_changed",
    ]
    assert items[0]["round_id"] == round_["id"]
    assert items[1]["note"] == "Asked for rate."
    assert items[2]["remind_on"] == tomorrow()
    assert (items[5]["from_stage"], items[5]["to_stage"]) == ("saved", "applied")
    assert (items[6]["from_stage"], items[6]["to_stage"]) == (None, "saved")
    assert {i["actor"] for i in items} == {"user"}
    assert stage_after == "applied"  # notes, follow-ups and rounds never move the stage


@pytest.mark.parametrize(
    "body",
    [
        {"type": "note"},  # a note needs words
        {"type": "note", "note": "   "},
        {"type": "follow_up_snoozed"},  # a snooze needs a date
        {"type": "follow_up_snoozed", "remind_on": "2020-01-01"},  # in the past
        {"type": "note", "note": "x", "remind_on": "2099-01-01"},  # only snoozes have a date
        {"type": "stage_changed", "to_stage": "ghosted"},  # stages move only by PATCH
        {"type": "note", "note": "x" * 2001},
    ],
)
async def test_co_trk_01_bad_events_are_refused(
    ingest_pool: AsyncConnectionPool, world: World, body: dict[str, Any]
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = saved(client, marker)
        response = client.post(f"/api/v1/applications/{app['id']}/events", json=body)
        far = client.post(
            f"/api/v1/applications/{app['id']}/events",
            json={"type": "follow_up_snoozed", "remind_on": "2099-01-01"},
        )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert far.status_code == 422  # at most 60 days ahead


async def test_h7_another_workspace_never_sees_or_adds_timeline_rows(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = saved(ravi, marker)
        ravi.post(f"/api/v1/applications/{app['id']}/events", json={"type": "note", "note": "a"})
    with signed_in_client("meera@example.com") as meera:
        read = meera.get(f"/api/v1/applications/{app['id']}/timeline")
        added = meera.post(
            f"/api/v1/applications/{app['id']}/events", json={"type": "note", "note": "mine"}
        )
    with signed_in_client("ravi@example.com") as ravi:
        notes = ravi.get(f"/api/v1/applications/{app['id']}/timeline").json()["items"]
    assert (read.status_code, added.status_code) == (404, 404)
    assert [i["note"] for i in notes if i["type"] == "note"] == ["a"]


async def test_co_trk_01_notes_are_sealed_at_rest_and_the_log_is_append_only(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = saved(client, marker)
        made = client.post(
            f"/api/v1/applications/{app['id']}/events",
            json={"type": "note", "note": "Rate 70 C2C, client Example Bank"},
        ).json()
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text FROM application_events t WHERE id = %s", (made["id"],)
        ).fetchone()
    assert row is not None
    assert "Example Bank" not in row[0]
    with (
        psycopg.connect(as_role("careeros_app")) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("UPDATE application_events SET at = now() WHERE id = %s", (made["id"],))


async def test_co_trk_01_the_same_idempotency_key_adds_one_row(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    key = {"Idempotency-Key": str(uuid7())}
    body = {"type": "follow_up_sent", "note": "Emailed Priya."}
    with signed_in_client("ravi@example.com") as client:
        app = saved(client, marker)
        path = f"/api/v1/applications/{app['id']}/events"
        first = client.post(path, json=body, headers=key)
        again = client.post(path, json=body, headers=key)
        other_body = client.post(path, json={"type": "note", "note": "x"}, headers=key)
        not_uuid = client.post(path, json=body, headers={"Idempotency-Key": "abc"})
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT count(*) FROM application_events WHERE application_id = %s"
            " AND type = 'follow_up_sent'",
            (app["id"],),
        ).fetchone()
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert again.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in first.headers
    assert found == (1,)
    assert other_body.status_code == 422
    assert other_body.json()["error"]["code"] == "idempotency_key_reused"
    assert not_uuid.status_code == 422

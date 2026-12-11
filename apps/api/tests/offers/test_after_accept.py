"""CO-OFR-08: after accepting, the person is OFFERED to pause autopilot and sent withdrawal-note
drafts for their other open applications. Nothing is changed or sent by this read."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def move(client: TestClient, app: Any, stage: str) -> Any:
    moved = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{app["version"]}"'},
    )
    assert moved.status_code == 200, moved.text
    return moved.json()


def apply_to(client: TestClient, job_id: str, stage: str) -> Any:
    app = client.post("/api/v1/applications", json={"job_id": job_id}).json()
    return move(client, app, stage)


async def test_co_ofr_08_after_accept_offers_a_pause_and_withdrawal_drafts(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        won = apply_to(client, jobs[0]["id"], "offer")
        open_one = apply_to(client, jobs[1]["id"], "interview")
        closed = apply_to(client, jobs[2]["id"], "rejected")
        offer = client.post(
            "/api/v1/offers",
            json={
                "application_id": won["id"],
                "tax_term": "c2c",
                "rate_amount": "85",
                "start_date": "2027-01-31",
            },
        ).json()
        before = client.get(f"/api/v1/offers/{offer['id']}/after-accept")
        client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={},
            headers={"Idempotency-Key": str(uuid7())},
        )
        got = client.get(f"/api/v1/offers/{offer['id']}/after-accept")
        settings = client.get("/api/v1/autopilot/settings").json()
        stage = client.get(f"/api/v1/applications/{open_one['id']}").json()["stage"]
    assert before.status_code == 404  # not accepted yet: nothing to offer
    body = got.json()
    assert got.status_code == 200, got.text
    assert body["autopilot"]["paused"] is False
    assert body["autopilot"]["pause_path"] == "/api/v1/autopilot/pause"
    assert body["autopilot"]["suggested_until"] == "2027-01-31"
    ids = [w["application_id"] for w in body["withdrawals"]]
    # Not the accepted one, not the rejected one (other tests may leave open ones behind).
    assert open_one["id"] in ids
    assert won["id"] not in ids
    note = next(w for w in body["withdrawals"] if w["application_id"] == open_one["id"])
    assert note["job_title"]
    assert "withdraw" in note["body"].lower()
    assert note["subject"]
    assert closed["id"] not in ids
    # A read only: autopilot untouched, the other application still where it was.
    assert settings["pause_until"] is None
    assert stage == "interview"


def test_co_ofr_08_after_accept_is_private(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        offer = ravi.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        ravi.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={},
            headers={"Idempotency-Key": str(uuid7())},
        )
    with signed_in_client("meera@example.com") as meera:
        other = meera.get(f"/api/v1/offers/{offer['id']}/after-accept")
    with signed_in_client("ravi@example.com") as ravi:
        ravi.cookies.clear()
        signed_out = ravi.get(f"/api/v1/offers/{offer['id']}/after-accept")
    assert (other.status_code, signed_out.status_code) == (404, 401)


def test_co_ofr_08_a_start_date_in_the_past_is_not_suggested(world: World) -> None:
    """A pause up to a past day (or no day) would end the pause, so no date is offered."""
    with signed_in_client("ravi@example.com") as client:
        offer = client.post(
            "/api/v1/offers",
            json={"tax_term": "c2c", "rate_amount": "90", "start_date": "2020-01-06"},
        ).json()
        client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={},
            headers={"Idempotency-Key": str(uuid7())},
        )
        got = client.get(f"/api/v1/offers/{offer['id']}/after-accept").json()
    assert got["autopilot"]["suggested_until"] is None

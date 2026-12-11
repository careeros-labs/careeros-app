"""Accept an offer: one contract with the offer's dates and rate, the application moved to
accepted through the tracker, and a 30-minute undo that puts everything back."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def accept(client: TestClient, offer: Any, **body: Any) -> Any:
    return client.post(
        f"/api/v1/offers/{offer['id']}/accept", json=body, headers={"Idempotency-Key": str(uuid7())}
    )


def application_at_offer_stage(client: TestClient, marker: str) -> Any:
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"]
    app = client.post("/api/v1/applications", json={"job_id": job}).json()
    moved = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": "offer"},
        headers={"If-Match": f'"{app["version"]}"'},
    )
    assert moved.status_code == 200, moved.text
    return moved.json()


async def test_co_ofr_08_accept_makes_one_contract_and_moves_the_application(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application_at_offer_stage(client, marker)
        offer = client.post(
            "/api/v1/offers",
            json={
                "application_id": app["id"],
                "tax_term": "c2c",
                "rate_amount": "85",
                "vendor_chain": ["Apex Staffing"],
                "end_client": "Example Bank",
                "net_days": 30,
                "start_date": "2027-01-31",
                "duration_months": 6,
            },
        ).json()
        first = accept(client, offer)
        again = accept(client, offer)
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        listed = [c["id"] for c in client.get("/api/v1/contracts").json()["items"]]
    assert (first.status_code, again.status_code) == (201, 200)
    contract = first.json()
    assert again.json()["id"] == contract["id"]
    assert (contract["client"], contract["vendor_chain"], contract["status"]) == (
        "Example Bank",
        ["Apex Staffing"],
        "active",
    )
    assert (contract["start_date"], contract["end_date"]) == ("2027-01-31", "2027-07-31")
    assert contract["rate_history"] == [
        {
            "amount": "85.00",
            "currency": "USD",
            "period": "hour",
            "tax_term": "c2c",
            "from_date": "2027-01-31",
        }
    ]
    assert contract["undo_until"] is not None
    assert stage == "accepted"
    assert contract["id"] in listed


async def test_co_ofr_08_undo_within_30_minutes_puts_everything_back(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application_at_offer_stage(client, marker)
        offer = client.post(
            "/api/v1/offers",
            json={"application_id": app["id"], "tax_term": "w2", "rate_amount": "70"},
        ).json()
        contract = accept(client, offer).json()
        undone = client.post(f"/api/v1/offers/{offer['id']}/accept/undo")
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        gone = client.get(f"/api/v1/contracts/{contract['id']}")
        twice = client.post(f"/api/v1/offers/{offer['id']}/accept/undo")
        accepted_again = accept(client, offer)
    assert undone.status_code == 204
    assert stage == "offer"
    assert (gone.status_code, twice.status_code) == (404, 404)
    assert accepted_again.status_code == 201


def test_co_ofr_08_undo_after_30_minutes_is_refused(admin_db: str, world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        contract = accept(client, offer).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE contracts SET undo_until = now() - interval '1 minute' WHERE id = %s",
                (contract["id"],),
            )
        late = client.post(f"/api/v1/offers/{offer['id']}/accept/undo")
        kept = client.get(f"/api/v1/contracts/{contract['id']}").json()
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "undo_window_passed"
    assert kept["undo_until"] is None
    assert (contract["application_id"], contract["start_date"], contract["end_date"]) == (
        None,
        None,
        None,
    )


def test_h7_another_workspace_cannot_accept_undo_or_read(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        offer = ravi.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        contract = accept(ravi, offer).json()
    with signed_in_client("meera@example.com") as meera:
        taken = accept(meera, offer)
        undone = meera.post(f"/api/v1/offers/{offer['id']}/accept/undo")
        read = meera.get(f"/api/v1/contracts/{contract['id']}")
        listed = [c["id"] for c in meera.get("/api/v1/contracts").json()["items"]]
    assert {taken.status_code, undone.status_code, read.status_code} == {404}
    assert contract["id"] not in listed


def test_co_ofr_08_an_end_before_the_start_is_refused(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = client.post(
            "/api/v1/offers",
            json={"tax_term": "c2c", "rate_amount": "90", "start_date": "2027-03-01"},
        ).json()
        both = accept(client, offer, start_date="2027-03-01", end_date="2027-02-01")
        only_end = accept(client, offer, end_date="2027-02-01")
    for answer in (both, only_end):
        assert answer.status_code == 422
        assert answer.json()["error"]["details"]["fields"][0]["loc"] == ["body", "end_date"]


async def test_co_ofr_08_undo_keeps_a_later_move_by_the_person(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application_at_offer_stage(client, marker)
        offer = client.post(
            "/api/v1/offers",
            json={"application_id": app["id"], "tax_term": "w2", "rate_amount": "70"},
        ).json()
        accept(client, offer)
        now = client.get(f"/api/v1/applications/{app['id']}").json()
        client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "withdrawn"},
            headers={"If-Match": f'"{now["version"]}"'},
        )
        undone = client.post(f"/api/v1/offers/{offer['id']}/accept/undo")
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
    assert undone.status_code == 204
    assert stage == "withdrawn"


async def test_co_ofr_08_the_database_refuses_a_late_delete(
    admin_db: str, app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        contract = accept(client, offer).json()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE contracts SET undo_until = now() - interval '1 minute' WHERE id = %s",
            (contract["id"],),
        )
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        cur = await conn.execute("DELETE FROM contracts WHERE id = %s", (contract["id"],))
    assert cur.rowcount == 0


def test_co_ofr_08_the_offer_shows_its_contract_even_after_a_reload(
    admin_db: str, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        before = client.get(f"/api/v1/offers/{offer['id']}").json()
        contract = accept(client, offer).json()
        after = client.get(f"/api/v1/offers/{offer['id']}").json()
        listed = next(
            o for o in client.get("/api/v1/offers").json()["items"] if o["id"] == offer["id"]
        )
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE contracts SET undo_until = now() - interval '1 minute' WHERE id = %s",
                (contract["id"],),
            )
        late = client.get(f"/api/v1/offers/{offer['id']}").json()
    assert before["contract"] is None
    assert after["contract"]["id"] == contract["id"]
    assert after["contract"]["undo_until"] == contract["undo_until"]
    assert listed["contract"]["id"] == contract["id"]
    assert (late["contract"]["id"], late["contract"]["undo_until"]) == (contract["id"], None)


async def test_d9_contracts_can_be_read_for_some_applications(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application_at_offer_stage(client, marker)
        offer = client.post(
            "/api/v1/offers",
            json={"application_id": app["id"], "tax_term": "w2", "rate_amount": "70"},
        ).json()
        linked = accept(client, offer).json()
        loose = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "90"}).json()
        unlinked = accept(client, loose).json()
        other = str(uuid7())
        found = client.get("/api/v1/contracts", params={"application_id": [app["id"], other]})
        too_many = client.get(
            "/api/v1/contracts", params={"application_id": [str(uuid7()) for _ in range(101)]}
        )
    assert found.status_code == 200, found.text
    ids = [c["id"] for c in found.json()["items"]]
    assert ids == [linked["id"]]
    assert unlinked["id"] not in ids
    assert too_many.status_code == 422

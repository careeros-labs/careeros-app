"""Apply runs (CO-APP-03 / -10 / -13, the honest first slice): a run is the record of one apply
attempt. No driver fills or sends anything; the run waits for the person, who presses Submit on the
employer's site and then says so. Nothing is recorded as submitted without that click."""

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.apply_runs.states import STATES, TERMINAL, can_move
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio
NOW = {"start_now": True}  # CO-APP-08: the lane switches are on by default


def test_co_app_03_legal_moves_are_the_listed_ones() -> None:
    assert can_move("queued", "needs_person")
    assert can_move("queued", "filling")
    assert can_move("filling", "needs_person")
    assert can_move("needs_person", "filling")
    for state in ("submitted", "failed", "cancelled"):
        assert can_move("needs_person", state)
        assert can_move("filling", state)


def test_co_app_03_a_finished_run_never_moves_again() -> None:
    for done in TERMINAL:
        assert not any(can_move(done, other) for other in STATES)
    assert not can_move("queued", "submitted")  # nothing is submitted before the person looks
    assert not can_move("queued", "queued")


def application(client: TestClient, marker: str) -> dict[str, object]:
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"]
    made: dict[str, object] = client.post("/api/v1/applications", json={"job_id": job}).json()
    return made


async def test_co_app_13_a_run_waits_for_the_person_and_sends_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        made = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
        assert made.status_code == 202, made.text
        run = made.json()
        read = client.get(f"/api/v1/runs/{run['id']}").json()
        again = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        listed = client.get(f"/api/v1/applications/{app['id']}/runs").json()["items"]
    assert run["state"] == "needs_person"
    assert run["reason"] == "The browser helper fills the form; you press Submit."
    assert run["proof_text"] is None
    assert run["proof_url"] is None
    assert read == run
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "run_already_open"
    assert stage == "saved"  # starting a run never says "applied"
    assert [r["id"] for r in listed] == [run["id"]]


async def test_co_app_10_the_person_says_submitted_and_the_proof_is_kept(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        done = client.post(
            f"/api/v1/runs/{run['id']}/submitted",
            json={
                "proof_text": "Thanks for applying, ref 4471",
                "proof_url": "https://example.com/c/4471",
            },
        )
        assert done.status_code == 200, done.text
        after = client.get(f"/api/v1/applications/{app['id']}").json()
        twice = client.post(f"/api/v1/runs/{run['id']}/submitted", json={})
        cancel = client.post(f"/api/v1/runs/{run['id']}/cancel")
        next_run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
    body = done.json()
    assert body["state"] == "submitted"
    assert body["finished_at"] is not None
    assert body["proof_text"] == "Thanks for applying, ref 4471"
    assert body["proof_url"] == "https://example.com/c/4471"
    assert after["stage"] == "applied"
    assert after["applied_at"] is not None
    assert twice.status_code == 409
    assert cancel.status_code == 409
    assert next_run.status_code == 409  # applied once: no second run (CO-APP-09)
    assert next_run.json()["error"]["code"] == "already_applied"


async def test_co_app_10_proof_may_be_empty_but_a_link_must_be_web(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        bad = client.post(f"/api/v1/runs/{run['id']}/submitted", json={"proof_url": "javascript:x"})
        ok = client.post(f"/api/v1/runs/{run['id']}/submitted", json={})
    assert bad.status_code == 422
    assert ok.status_code == 200
    assert ok.json()["proof_text"] is None


async def test_co_app_13_cancel_ends_the_run_and_leaves_the_stage(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        cancelled = client.post(f"/api/v1/runs/{run['id']}/cancel")
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        again = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["finished_at"]
    assert stage == "saved"
    assert again.status_code == 202  # a cancelled run no longer blocks a new one


async def test_h7_runs_are_private_and_need_sign_in(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = application(ravi, marker)
        run = ravi.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
    with signed_in_client("meera@example.com") as meera:
        seen = [
            meera.get(f"/api/v1/runs/{run['id']}").status_code,
            meera.post(f"/api/v1/runs/{run['id']}/cancel").status_code,
            meera.post(f"/api/v1/runs/{run['id']}/submitted", json={}).status_code,
            meera.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).status_code,
            meera.get(f"/api/v1/applications/{app['id']}/runs").status_code,
        ]
    assert seen == [404, 404, 404, 404, 404]
    with signed_in_client("ravi@example.com") as anon:
        anon.cookies.clear()
        assert anon.get(f"/api/v1/runs/{run['id']}").status_code == 401
        assert anon.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).status_code in (
            401,
            403,
        )
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT state FROM apply_runs WHERE id = %s", (run["id"],)).fetchone()
    assert row == ("needs_person",)  # Meera's tries changed nothing


async def test_co_app_13_a_saved_job_with_a_run_is_not_unsaved_silently(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
        gone = client.delete(f"/api/v1/applications/{app['id']}")
    assert gone.status_code == 409


async def test_co_app_13_a_cancelled_run_does_not_block_unsave_but_a_submitted_one_does(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        client.post(f"/api/v1/runs/{run['id']}/cancel")
        gone = client.delete(f"/api/v1/applications/{app['id']}")
        again = application(client, marker)
        second = client.post(f"/api/v1/applications/{again['id']}/runs", json=NOW).json()
        client.post(f"/api/v1/runs/{second['id']}/submitted", json={})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE applications SET stage = 'saved' WHERE id = %s", (again["id"],))
        kept = client.delete(f"/api/v1/applications/{again['id']}")
    assert gone.status_code == 204
    assert kept.status_code == 409


async def test_listing_runs_takes_no_row_lock(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        with psycopg.connect(admin_db) as holder:
            holder.execute("SELECT 1 FROM applications WHERE id = %s FOR UPDATE", (app["id"],))
            listed = client.get(f"/api/v1/applications/{app['id']}/runs")
    assert listed.status_code == 200  # would hang until the lock timeout if the list locked the row

"""Saving a job can be undone while it is only saved; a job with real history stays. Fictional
people only."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio


def save(client: TestClient, job: str) -> dict[str, Any]:
    saved: dict[str, Any] = client.post("/api/v1/applications", json={"job_id": job}).json()
    return saved


def unsave(client: TestClient, app: dict[str, Any]) -> Any:
    return client.delete(f"/api/v1/applications/{app['id']}")


async def test_co_ai_07_a_saved_job_can_be_unsaved_and_saved_again(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        job = job_ids(client, marker)[0]
        first = save(client, job)
        gone = unsave(client, first)
        mine = client.get(f"/api/v1/jobs/{job}").json()["my_application"]
        listed = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
        again = client.post("/api/v1/applications", json={"job_id": job})
    assert gone.status_code == 204, gone.text
    assert mine is None
    assert first["id"] not in listed
    assert again.status_code == 201


async def test_co_trk_01_a_job_with_history_stays_with_a_plain_reason(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        applied, noted = (save(client, job) for job in job_ids(client, marker)[:2])
        move(client, applied, "applied")
        client.post(
            f"/api/v1/applications/{noted['id']}/events", json={"type": "note", "note": "x"}
        )
        refused = [unsave(client, applied), unsave(client, noted)]
        still = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
    for answer in refused:
        assert (answer.status_code, answer.json()["error"]["code"]) == (
            409,
            "application_has_history",
        )
    assert {applied["id"], noted["id"]} <= set(still)


async def test_h7_only_the_person_can_unsave(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        mine = save(ravi, job_ids(ravi, marker)[0])
        with signed_in_client("meera@example.com") as meera:
            stranger = unsave(meera, mine)
        ravi.cookies.clear()
        signed_out = unsave(ravi, mine)
    with signed_in_client("ravi@example.com") as ravi:
        assert unsave(ravi, mine).status_code == 204  # leave nothing behind
    assert (stranger.status_code, stranger.json()["error"]["code"]) == (404, "not_found")
    assert signed_out.status_code == 401


async def test_co_trk_01_the_database_never_lets_the_app_delete_a_real_application(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = move(client, save(client, job_ids(client, marker)[0]), "applied")
    with psycopg.connect(admin_db) as conn:
        owner = conn.execute(
            "SELECT user_id, workspace_id FROM applications WHERE id = %s", (app["id"],)
        ).fetchone()
    assert owner is not None
    # As the app's own role, without the service's checks: the delete touches nothing.
    async with scoped_tx(app_pool, user_id=owner[0], workspace_id=owner[1]) as conn:
        cur = await conn.execute("DELETE FROM applications WHERE id = %s", (app["id"],))
        deleted = cur.rowcount
    assert deleted == 0

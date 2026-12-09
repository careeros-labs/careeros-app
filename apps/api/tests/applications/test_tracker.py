"""The tracker: save a job once, move it through stages safely, and keep it private."""

from typing import get_args
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.schemas import JobWorkplace
from careeros_api.jobs.schemas import Workplace
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def job_ids(client: TestClient, marker: str) -> list[str]:
    items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    return [item["id"] for item in items]


def move(client: TestClient, app: dict[str, object], stage: str) -> dict[str, object]:
    response = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{app["version"]}"'},
    )
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


async def test_h4_saving_a_job_twice_gives_the_same_application(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = job_ids(client, marker)[0]
        first = client.post("/api/v1/applications", json={"job_id": job})
        again = client.post("/api/v1/applications", json={"job_id": job})
        card = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert first.json()["stage"] == "saved"
    assert first.json()["job"]["workplace"] is None  # the newest job, Data Analyst, states none
    assert card["my_application"] == {"id": first.json()["id"], "stage": "saved"}


async def test_co_trk_01_moving_stages_keeps_a_timeline_and_sets_applied_at(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = client.post(
            "/api/v1/applications", json={"job_id": job_ids(client, marker)[0]}
        ).json()
        applied = move(client, app, "applied")
        same = move(client, applied, "applied")
        vendor = move(client, same, "submitted_by_vendor")
    assert (applied["version"], same["version"], vendor["version"]) == (2, 2, 3)
    assert applied["applied_at"] is not None
    assert vendor["applied_at"] == applied["applied_at"]
    with psycopg.connect(admin_db) as conn:
        events = conn.execute(
            "SELECT from_stage, to_stage, actor FROM application_events"
            " WHERE application_id = %s ORDER BY at",
            (app["id"],),
        ).fetchall()
    assert events == [
        (None, "saved", "user"),
        ("saved", "applied", "user"),
        ("applied", "submitted_by_vendor", "user"),
    ]


async def test_co_trk_01_an_old_version_gets_409_and_changes_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = client.post(
            "/api/v1/applications", json={"job_id": job_ids(client, marker)[0]}
        ).json()
        move(client, app, "applied")
        stale = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "rejected"},
            headers={"If-Match": "1"},
        )
        missing = client.patch(f"/api/v1/applications/{app['id']}", json={"stage": "rejected"})
        now = client.get(f"/api/v1/applications/{app['id']}").json()
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "conflict"
    assert missing.status_code == 422
    assert now["stage"] == "applied"


async def test_co_trk_01_list_is_newest_change_first_with_stage_filter_and_pages(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("meera@example.com") as client:
        jobs = job_ids(client, marker)
        apps = [client.post("/api/v1/applications", json={"job_id": job}).json() for job in jobs]
        move(client, apps[0], "interview")
        mine = {a["id"] for a in apps}
        listed = [
            a["id"] for a in client.get("/api/v1/applications").json()["items"] if a["id"] in mine
        ]
        interviews = client.get("/api/v1/applications", params={"stage": "interview"}).json()[
            "items"
        ]
        seen: list[str] = []
        params: dict[str, str | int] = {"limit": 1}
        while True:
            body = client.get("/api/v1/applications", params=params).json()
            seen += [a["id"] for a in body["items"]]
            if body["next_cursor"] is None:
                break
            params["cursor"] = body["next_cursor"]
    assert listed[0] == apps[0]["id"]
    assert [a["id"] for a in interviews if a["id"] in mine] == [apps[0]["id"]]
    assert mine <= set(seen)
    assert len(seen) == len(set(seen))


async def test_co_trk_01_writes_need_the_csrf_token(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = job_ids(client, marker)[0]
        del client.headers["X-CSRF-Token"]
        response = client.post("/api/v1/applications", json={"job_id": job})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_h7_another_users_application_is_not_found(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = ravi.post("/api/v1/applications", json={"job_id": job_ids(ravi, marker)[0]}).json()
    with signed_in_client("meera@example.com") as meera:
        read = meera.get(f"/api/v1/applications/{app['id']}")
        change = meera.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "rejected"},
            headers={"If-Match": "1"},
        )
        listed = [a["id"] for a in meera.get("/api/v1/applications").json()["items"]]
    assert (read.status_code, change.status_code) == (404, 404)
    assert app["id"] not in listed


async def test_h7_cannot_save_another_workspaces_private_job(world: World, admin_db: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES ('paste', %s, 'https://x.example', 'Private', 't', '{}', '\\x00',"
            " now(), now(), %s)"
            " RETURNING id",
            (uuid7().hex, world.meera.workspace_id),
        ).fetchone()
    assert row is not None
    with signed_in_client("ravi@example.com") as client:
        response = client.post("/api/v1/applications", json={"job_id": str(row[0])})
    assert response.status_code == 404


@pytest.mark.parametrize("tag", ['"1"', 'W/"1"', "1"])
async def test_co_trk_01_if_match_takes_the_etag_forms(
    ingest_pool: AsyncConnectionPool, world: World, tag: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        created = client.post("/api/v1/applications", json={"job_id": job_ids(client, marker)[0]})
        moved = client.patch(
            f"/api/v1/applications/{created.json()['id']}",
            json={"stage": "applied"},
            headers={"If-Match": tag},
        )
        read = client.get(f"/api/v1/applications/{created.json()['id']}")
    assert created.headers["etag"] == '"1"'
    assert moved.status_code == 200
    assert moved.headers["etag"] == '"2"'
    assert read.headers["etag"] == '"2"'


async def test_co_trk_01_a_broken_if_match_is_refused(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = client.post(
            "/api/v1/applications", json={"job_id": job_ids(client, marker)[0]}
        ).json()
        response = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "applied"},
            headers={"If-Match": "*"},
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_co_trk_01_application_shows_the_jobs_workplace(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        java = job_ids(client, marker)[2]
        saved = client.post("/api/v1/applications", json={"job_id": java}).json()
    assert saved["job"]["workplace"] == "hybrid"


def test_application_workplace_values_match_the_jobs() -> None:
    assert get_args(JobWorkplace) == get_args(Workplace)

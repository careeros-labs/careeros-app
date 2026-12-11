"""Apply-run guards: CO-API-04 (Idempotency-Key on start and submitted) and CO-APP-09 (never apply
twice to the same job, or the same posting under another job id)."""

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.apply_runs.test_apply_runs import application
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio
NOW = {"start_now": True}  # CO-APP-08: the lane switches are on by default


def hdr(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key}


async def test_co_api_04_same_key_on_start_gives_the_first_answer(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    key = str(uuid4())
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/runs"
        first = client.post(url, json=NOW, headers=hdr(key))
        again = client.post(url, json=NOW, headers=hdr(key))
        listed = client.get(url).json()["items"]
        plain = client.post(url, json=NOW)  # no key: the old rule, a second open run is a 409
    assert first.status_code == 202
    assert again.status_code == 202
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert len(listed) == 1
    assert plain.status_code == 409


async def test_co_api_04_a_key_used_for_another_application_is_refused(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    key = str(uuid4())
    with signed_in_client("ravi@example.com") as client:
        one = application(client, marker)
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        other = client.post("/api/v1/applications", json={"job_id": jobs[1]["id"]}).json()
        client.post(f"/api/v1/applications/{one['id']}/runs", json=NOW, headers=hdr(key))
        clash = client.post(f"/api/v1/applications/{other['id']}/runs", json=NOW, headers=hdr(key))
    assert clash.status_code == 422
    assert clash.json()["error"]["code"] == "idempotency_key_reused"


async def test_co_api_04_same_key_on_submitted_gives_the_first_answer(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    key = str(uuid4())
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        url = f"/api/v1/runs/{run['id']}/submitted"
        first = client.post(url, json={"proof_text": "ref 1"}, headers=hdr(key))
        again = client.post(url, json={"proof_text": "ref 1"}, headers=hdr(key))
        plain = client.post(url, json={})
    assert first.status_code == 200
    assert again.status_code == 200
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    assert plain.status_code == 409  # without the key a second "submitted" is still refused


async def test_co_api_04_a_key_older_than_a_day_is_forgotten(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    key = str(uuid4())
    with signed_in_client("ravi@example.com") as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/runs"
        first = client.post(url, json=NOW, headers=hdr(key)).json()
        client.post(f"/api/v1/runs/{first['id']}/cancel")
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE apply_runs SET started_at = now() - interval '25 hours' WHERE id = %s",
                (first["id"],),
            )
        second = client.post(url, json=NOW, headers=hdr(key))
    assert second.status_code == 202
    assert second.json()["id"] != first["id"]


def copy_job(admin_db: str, job_id: str) -> str:
    """The same posting seen again under another job id (same company, same title)."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (board_id, company_id, source, source_job_id, url, apply_url, title,"
            " raw_text, raw_json, content_hash, posted_at, first_seen_at, last_seen_at)"
            " SELECT board_id, company_id, source, source_job_id ||"
            " '-' || substr(uuidv7()::text, 25), url || '?copy',"
            " apply_url, title, raw_text, raw_json, content_hash, posted_at, first_seen_at,"
            " last_seen_at"
            " FROM jobs WHERE id = %s RETURNING id",
            (job_id,),
        ).fetchone()
        assert row is not None
        conn.execute(
            "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
            " SELECT %s, schema_version, rules_version, facts, enriched_at FROM job_facts"
            " WHERE job_id = %s",
            (row[0], job_id),
        )
    return str(row[0])


def first_job(client: TestClient, marker: str) -> str:
    return str(client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"])


async def test_co_app_09_an_applied_application_for_the_same_job_blocks_a_run(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = first_job(client, marker)
        done = client.post("/api/v1/applications/submitted", json={"job_id": job}).json()
        blocked = client.post(f"/api/v1/applications/{done['application']['id']}/runs", json=NOW)
    assert blocked.status_code == 409, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "already_applied"
    assert error["details"]["application_id"] == done["application"]["id"]


async def test_co_app_09_the_same_posting_under_another_job_id_blocks_a_run(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = first_job(client, marker)
        done = client.post("/api/v1/applications/submitted", json={"job_id": job}).json()
        twin = copy_job(admin_db, job)
        saved = client.post("/api/v1/applications", json={"job_id": twin}).json()
        blocked = client.post(f"/api/v1/applications/{saved['id']}/runs", json=NOW)
        # a different title at the same company is a different job: no block
        other = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        free = next(j["id"] for j in other if j["id"] not in (job, twin))
        fresh = client.post("/api/v1/applications", json={"job_id": free}).json()
        ok = client.post(f"/api/v1/applications/{fresh['id']}/runs", json=NOW)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "already_applied"
    assert blocked.json()["error"]["details"]["application_id"] == done["application"]["id"]
    assert ok.status_code == 202


async def test_co_app_09_a_submitted_run_blocks_even_if_the_stage_was_moved_back(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = first_job(client, marker)
        app = client.post("/api/v1/applications", json={"job_id": job}).json()
        run = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW).json()
        client.post(f"/api/v1/runs/{run['id']}/submitted", json={})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE applications SET stage = 'saved' WHERE id = %s", (app["id"],))
        blocked = client.post(f"/api/v1/applications/{app['id']}/runs", json=NOW)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "already_applied"
    assert blocked.json()["error"]["details"]["application_id"] == app["id"]

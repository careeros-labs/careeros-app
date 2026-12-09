"""Export all my data (book api.md §12 row `POST /me/export`; security.md §5.3).

People are made fresh for each test, so their exports and rate limits never mix with others'.
"""

import json
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account import tasks
from careeros_api.platform import crypto
from careeros_api.platform.worker.runner import run_once
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
LEASE = timedelta(seconds=30)


def fresh_email() -> str:
    return f"lina-{uuid7().hex[-10:]}@example.com"


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def me(client: TestClient) -> tuple[UUID, UUID]:
    found = client.get("/api/v1/me").json()
    return UUID(found["id"]), UUID(found["workspace_id"])


def fill_account(client: TestClient, marker: str) -> dict[str, Any]:
    """A profile with sealed preferences and contact, a resume, an application with a round, a
    saved search and a captured job."""
    profile = client.post("/api/v1/profiles", json={"name": "Data roles"}).json()
    prefs = {"titles": ["Data Engineer"], "work_status": "green_card", "work_status_consent": True}
    put = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
    assert put.status_code == 200, put.text
    contact = {"first_name": "Lina", "city": "Austin"}
    assert client.put(f"/api/v1/profiles/{profile['id']}/contact", json=contact).status_code == 200
    resume = client.post(
        "/api/v1/resumes",
        files={"file": ("lina.pdf", pdf_with_lines("Lina Example", "Spark and Kafka"), "x")},
    )
    assert resume.status_code == 201, resume.text
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    application = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
    round_in = {
        "round_type": "vendor_screen",
        "starts_at": "2027-03-16T10:00:00-05:00",
        "other_tz": "America/Chicago",
        "notes": "Ask about the end client.",
    }
    made = client.post(f"/api/v1/applications/{application['id']}/rounds", json=round_in)
    assert made.status_code == 201, made.text
    search = {"name": "Remote data", "filters": {"q": "data"}, "notify": True}
    assert client.post("/api/v1/saved-searches", json=search).status_code == 201
    captured = client.post(
        "/api/v1/jobs/capture",
        json={"url": f"https://careers.example.com/{marker}", "posting": {"title": "Captured"}},
    )
    assert captured.status_code == 201, captured.text
    return {"profile": profile, "application": application}


async def work_all(app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool) -> None:
    """What the scheduler and the worker do: queue due account work, then run all of it."""
    await tasks.enqueue_due(app_pool, queue_pool)
    handlers = tasks.handlers(app_pool, KEK)
    while await run_once(queue_pool, handlers, "test-worker", LEASE):
        pass


async def test_co_adm_01_export_holds_everything_the_person_owns_opened(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    marker = await seed(ingest_pool)
    email = fresh_email()
    with signed_in_client(email) as client:
        filled = fill_account(client, marker)
        asked = client.post("/api/v1/me/export")
        assert asked.status_code == 202, asked.text
        export = asked.json()
        assert export["status"] == "preparing"
        await work_all(app_pool, queue_pool)
        ready = client.get(f"/api/v1/me/exports/{export['id']}").json()
        file = client.get(f"/api/v1/me/exports/{export['id']}/file")
    assert ready["status"] == "ready"
    assert ready["expires_at"] is not None
    assert file.status_code == 200, file.text
    assert file.headers["cache-control"] == "no-store"
    assert file.headers["content-disposition"].startswith("attachment;")
    data = json.loads(file.content)
    assert data["account"]["email"] == email
    profile = data["profiles"][0]
    assert profile["preferences"]["work_status"] == "green_card"
    assert profile["contact"]["first_name"] == "Lina"
    assert "Spark and Kafka" in [line["text"] for line in data["resumes"][0]["lines"]]
    application = data["applications"][0]
    assert application["id"] == filled["application"]["id"]
    assert application["interview_rounds"][0]["notes"] == "Ask about the end client."
    assert data["saved_searches"][0]["notify"] is True
    assert {c["purpose"] for c in data["consents"]} >= {"terms", "privacy", "age_18_or_older"}
    assert [job["title"] for job in data["captured_jobs"]] == ["Captured"]


async def test_co_adm_01_nobody_else_can_see_or_download_an_export(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client(fresh_email()) as owner:
        export = owner.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        assert owner.get(f"/api/v1/me/exports/{export['id']}/file").status_code == 200
    with signed_in_client("meera@example.com") as meera:
        seen = meera.get(f"/api/v1/me/exports/{export['id']}")
        fetched = meera.get(f"/api/v1/me/exports/{export['id']}/file")
    assert (seen.status_code, fetched.status_code) == (404, 404)
    assert fetched.json()["error"]["code"] == "not_found"


async def test_co_adm_01_an_export_link_ends_after_24_hours(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        export = client.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        ready = client.get(f"/api/v1/me/exports/{export['id']}").json()
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE account_exports SET expires_at = now() - interval '1 second' WHERE id = %s",
                (export["id"],),
            )
        late = client.get(f"/api/v1/me/exports/{export['id']}/file")
        status = client.get(f"/api/v1/me/exports/{export['id']}").json()["status"]
    lifetime = _at(ready["expires_at"]) - _at(ready["ready_at"])
    assert timedelta(hours=23, minutes=59) < lifetime <= timedelta(hours=24)
    assert late.status_code == 404
    assert status == "expired"


def test_co_adm_01_export_requests_are_rate_limited(world: World) -> None:
    with signed_in_client(fresh_email(), limit_account_export_per_user=1) as client:
        first = client.post("/api/v1/me/export")
        second = client.post("/api/v1/me/export")
    assert first.status_code == 202
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"
    assert int(second.headers["retry-after"]) > 0


def test_co_adm_01_export_needs_a_recent_sign_in(admin_db: str, world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE sessions SET reauth_at = now() - interval '11 minutes' WHERE user_id = %s",
                (user_id,),
            )
        export = client.post("/api/v1/me/export")
    assert export.status_code == 403
    assert export.json()["error"]["code"] == "reauth_required"

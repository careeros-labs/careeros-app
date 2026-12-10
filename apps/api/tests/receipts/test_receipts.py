"""D7 receipt vault: proof of each application. The posting is copied when the application first
becomes applied (once), or on request; a pasted confirmation or a screenshot / PDF is sealed with
the person's key. Private to the workspace; downloadable."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64  # the PNG signature; the body is not checked further


def fresh_email() -> str:
    return f"receipts-{uuid7().hex[-10:]}@example.com"


def application(client: TestClient, marker: str) -> Any:
    items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    job = next(item["id"] for item in items if item["title"].startswith("Java Developer"))
    made = client.post("/api/v1/applications", json={"job_id": job}).json()
    return made


def move(client: TestClient, app: Any, stage: str) -> Any:
    now = client.get(f"/api/v1/applications/{app['id']}").json()
    moved = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{now["version"]}"'},
    )
    assert moved.status_code == 200, moved.text
    return moved.json()


def receipts(client: TestClient, app: Any) -> Any:
    return client.get(f"/api/v1/applications/{app['id']}/receipts")


async def test_d7_the_first_applied_move_keeps_one_copy_of_the_posting(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        before = receipts(client, app).json()["items"]
        move(client, app, "applied")
        move(client, app, "saved")
        move(client, app, "applied")  # applied again: still one automatic copy
        items = receipts(client, app).json()["items"]
        got = client.get(f"/api/v1/applications/{app['id']}/receipts/{items[0]['id']}/download")
    assert before == []
    assert [(i["kind"], i["automatic"]) for i in items] == [("posting", True)]
    assert got.status_code == 200
    assert got.headers["content-disposition"].startswith("attachment;")
    posting = got.json()
    assert marker in posting["title"]
    assert posting["url"].startswith("https://jobs.example.com/")
    assert "Spring Boot" in posting["text"]


async def test_d7_save_the_posting_now_on_request_once_per_content(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/receipts/posting"
        first = client.post(url)
        again = client.post(url)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert first.json()["automatic"] is False


async def test_d7_a_pasted_confirmation_is_sealed_and_comes_back_as_text(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/receipts/text"
        words = f"Thank you for applying, confirmation {marker}"
        made = client.post(url, json={"text": words, "happened_at": "2027-01-05T10:00:00Z"})
        ssn = client.post(url, json={"text": "My SSN is 123-45-6789"})
        got = client.get(f"/api/v1/applications/{app['id']}/receipts/{made.json()['id']}/download")
    assert made.status_code == 201, made.text
    assert made.json()["happened_at"].startswith("2027-01-05")
    assert ssn.status_code == 422
    assert got.text == words
    assert got.headers["content-type"].startswith("text/plain")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT body, sealed FROM application_receipts WHERE id = %s", (made.json()["id"],)
        ).fetchone()
    assert row is not None
    assert row[1] is True
    assert marker.encode() not in bytes(row[0])


async def test_d7_a_screenshot_is_kept_and_other_files_are_refused(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        url = f"/api/v1/applications/{app['id']}/receipts/files"
        made = client.post(url, files={"file": ("done.png", PNG, "image/png")})
        exe = client.post(url, files={"file": ("x.png", b"MZ\x90\x00" * 20, "image/png")})
        big = client.post(url, files={"file": ("big.pdf", b"%PDF-" + b"0" * 10_000_000)})
        got = client.get(f"/api/v1/applications/{app['id']}/receipts/{made.json()['id']}/download")
    assert made.status_code == 201, made.text
    assert made.json()["content_type"] == "image/png"
    assert (exe.status_code, big.status_code) == (415, 413)
    assert got.content == PNG
    assert got.headers["content-type"] == "image/png"


async def test_d7_another_workspace_cannot_see_or_take_the_proof(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = application(ravi, marker)
        made = ravi.post(f"/api/v1/applications/{app['id']}/receipts/posting").json()
    with signed_in_client("meera@example.com") as meera:
        listed = receipts(meera, app)
        taken = meera.get(f"/api/v1/applications/{app['id']}/receipts/{made['id']}/download")
        added = meera.post(f"/api/v1/applications/{app['id']}/receipts/posting")
    assert {listed.status_code, taken.status_code, added.status_code} == {404}


async def test_d7_a_receipt_can_be_deleted(ingest_pool: AsyncConnectionPool, world: World) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = application(client, marker)
        made = client.post(f"/api/v1/applications/{app['id']}/receipts/posting").json()
        gone = client.delete(f"/api/v1/applications/{app['id']}/receipts/{made['id']}")
        after = receipts(client, app).json()["items"]
    assert gone.status_code == 204
    assert after == []

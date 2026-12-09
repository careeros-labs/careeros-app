"""Bulk edit on the tracker: each row keeps its own version check."""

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


def saved_apps(client: TestClient, marker: str) -> list[dict[str, object]]:
    items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    return [
        client.post("/api/v1/applications", json={"job_id": item["id"]}).json() for item in items
    ]


def bulk(client: TestClient, body: dict[str, object]) -> list[dict[str, object]]:
    response = client.post("/api/v1/applications/bulk", json=body)
    assert response.status_code == 200, response.text
    results: list[dict[str, object]] = response.json()["results"]
    return results


def ref(app: dict[str, object], version: object = None) -> dict[str, object]:
    return {"id": app["id"], "version": version or app["version"]}


async def test_co_trk_01_bulk_stage_change_reports_each_row(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        first, second, third = saved_apps(client, marker)[:3]
        results = bulk(
            client,
            {
                "action": "set_stage",
                "stage": "applied",
                "items": [ref(first), ref(second, 7), ref(third)],
            },
        )
        again = bulk(client, {"action": "set_stage", "stage": "applied", "items": [ref(first, 2)]})
        read = client.get(f"/api/v1/applications/{second['id']}").json()
    assert [r["outcome"] for r in results] == ["changed", "conflict", "changed"]
    assert results[0]["application"]["stage"] == "applied"  # type: ignore[index]
    assert results[0]["application"]["version"] == 2  # type: ignore[index]
    assert results[0]["application"]["applied_at"] is not None  # type: ignore[index]
    assert results[1]["application"] is None
    assert again[0]["outcome"] == "unchanged"
    assert read["stage"] == "saved"


async def test_co_trk_01_bulk_tags_and_archive_change_the_version_and_the_list(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("meera@example.com") as client:
        first, second = saved_apps(client, marker)[:2]
        tagged = bulk(client, {"action": "add_tag", "tag": " referral ", "items": [ref(first)]})
        twice = bulk(client, {"action": "add_tag", "tag": "referral", "items": [ref(first, 2)]})
        by_tag = client.get("/api/v1/applications", params={"tag": "referral"}).json()["items"]
        archived = bulk(client, {"action": "archive", "items": [ref(second)]})
        listed = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
        shelf = client.get("/api/v1/applications", params={"archived": True}).json()["items"]
        back = bulk(client, {"action": "unarchive", "items": [ref(second, 2)]})
        untag = bulk(client, {"action": "remove_tag", "tag": "referral", "items": [ref(first, 2)]})
    assert tagged[0]["application"]["tags"] == ["referral"]  # type: ignore[index]
    assert twice[0]["outcome"] == "unchanged"
    assert [a["id"] for a in by_tag] == [first["id"]]
    assert archived[0]["application"]["archived_at"] is not None  # type: ignore[index]
    assert second["id"] not in listed
    assert [a["id"] for a in shelf] == [second["id"]]
    assert back[0]["application"]["archived_at"] is None  # type: ignore[index]
    assert untag[0]["application"]["tags"] == []  # type: ignore[index]


async def test_co_trk_01_bulk_refuses_a_missing_stage_or_tag_and_too_many_rows(
    world: World,
) -> None:
    item = {"id": "0193b0a0-0000-7000-8000-0000000000f1", "version": 1}
    with signed_in_client("ravi@example.com") as client:
        no_stage = client.post(
            "/api/v1/applications/bulk", json={"action": "set_stage", "items": [item]}
        )
        no_tag = client.post(
            "/api/v1/applications/bulk", json={"action": "add_tag", "items": [item]}
        )
        too_many = client.post(
            "/api/v1/applications/bulk", json={"action": "archive", "items": [item] * 101}
        )
    assert (no_stage.status_code, no_tag.status_code, too_many.status_code) == (422, 422, 422)


async def test_co_trk_01_list_sorts_by_oldest_change_with_pages(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        apps = saved_apps(client, marker)
        mine = {str(a["id"]) for a in apps}
        seen: list[str] = []
        params: dict[str, str | int] = {"limit": 1, "sort": "changed_asc"}
        while True:
            body = client.get("/api/v1/applications", params=params).json()
            seen += [a["id"] for a in body["items"]]
            if body["next_cursor"] is None:
                break
            params["cursor"] = body["next_cursor"]
        newest = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
    ordered = [i for i in seen if i in mine]
    assert ordered == [i for i in reversed(newest) if i in mine]
    assert len(seen) == len(set(seen))


async def test_h7_bulk_on_another_users_application_is_not_found(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = saved_apps(ravi, marker)[0]
    with signed_in_client("meera@example.com") as meera:
        results = bulk(meera, {"action": "archive", "items": [ref(app)]})
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"/api/v1/applications/{app['id']}").json()
    assert results == [{"id": app["id"], "outcome": "not_found", "application": None}]
    assert still["archived_at"] is None


async def test_bulk_needs_sign_in_and_the_csrf_token(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(
        create_app(settings, MemoryMailer()), base_url="https://testserver"
    ) as anonymous:
        changed = anonymous.post("/api/v1/applications/bulk", json={})
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        refused = client.post("/api/v1/applications/bulk", json={})
    assert changed.status_code == 401
    assert refused.status_code == 403

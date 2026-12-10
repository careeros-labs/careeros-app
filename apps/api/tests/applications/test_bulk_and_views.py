"""Bulk edit and saved views on the tracker: each row keeps its own version check, and a view is
one person's own."""

import psycopg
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


VIEW = {
    "name": "Waiting longest",
    "settings": {
        "tab": "active",
        "layout": "table",
        "tag": "referral",
        "archived": False,
        "sort": "changed_asc",
        "columns": ["company", "stage", "tags"],
    },
}


async def test_co_trk_01_saved_views_are_saved_listed_replaced_and_deleted(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = client.post("/api/v1/applications/views", json=VIEW)
        changed = {**VIEW, "settings": {**VIEW["settings"], "layout": "board"}}  # type: ignore[dict-item]
        same_name = client.post("/api/v1/applications/views", json=changed)
        listed = client.get("/api/v1/applications/views").json()
        bad = client.post(
            "/api/v1/applications/views",
            json={**VIEW, "settings": {**VIEW["settings"], "sort": "salary"}},  # type: ignore[dict-item]
        )
        gone = client.delete(f"/api/v1/applications/views/{made.json()['id']}")
        after = client.get("/api/v1/applications/views").json()
    assert (made.status_code, same_name.status_code) == (201, 200)
    assert same_name.json()["id"] == made.json()["id"]
    assert [v["settings"]["layout"] for v in listed] == ["board"]
    assert bad.status_code == 422
    assert gone.status_code == 204
    assert after == []


async def test_h7_another_users_views_are_invisible_and_cannot_be_deleted(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post("/api/v1/applications/views", json=VIEW).json()
    with signed_in_client("meera@example.com") as meera:
        listed = meera.get("/api/v1/applications/views").json()
        deleted = meera.delete(f"/api/v1/applications/views/{made['id']}")
    assert listed == []
    assert deleted.status_code == 404
    # The database wall too: careeros_app inside Meera's workspace sees no row of Ravi's.
    with psycopg.connect(as_role("careeros_app")) as conn:
        conn.execute(
            "SELECT set_config('app.workspace_id', %s, true)", (str(world.meera.workspace_id),)
        )
        conn.execute("SELECT set_config('app.user_id', %s, true)", (str(world.meera.user_id),))
        rows = conn.execute("SELECT count(*) FROM application_views").fetchone()
    assert rows == (0,)


async def test_views_and_bulk_need_sign_in_and_the_csrf_token(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(
        create_app(settings, MemoryMailer()), base_url="https://testserver"
    ) as anonymous:
        listed = anonymous.get("/api/v1/applications/views")
        changed = anonymous.post("/api/v1/applications/bulk", json={})
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        saved = client.post("/api/v1/applications/views", json=VIEW)
    assert (listed.status_code, changed.status_code) == (401, 401)
    assert saved.status_code == 403


async def test_co_trk_01_bulk_stage_change_writes_a_timeline_row_per_changed_row(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        first, second, stale = saved_apps(client, marker)[:3]
        bulk(
            client,
            {
                "action": "set_stage",
                "stage": "applied",
                "items": [ref(first), ref(second), ref(stale, 9)],
            },
        )
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT application_id::text, from_stage, to_stage FROM application_events"
            " WHERE application_id = ANY(%s::uuid[]) AND to_stage = 'applied'",
            ([first["id"], second["id"], stale["id"]],),
        ).fetchall()
    assert sorted(rows) == sorted(
        [(first["id"], "saved", "applied"), (second["id"], "saved", "applied")]
    )


async def test_co_trk_01_tags_refuse_control_characters_and_ignore_case(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("meera@example.com") as client:
        app = saved_apps(client, marker)[0]
        nul = client.post(
            "/api/v1/applications/bulk",
            json={"action": "add_tag", "tag": "a\x00b", "items": [ref(app)]},
        )
        listed = client.get("/api/v1/applications", params={"tag": "a\x00b"})
        upper = bulk(client, {"action": "add_tag", "tag": "Referral", "items": [ref(app)]})
        lower = bulk(client, {"action": "add_tag", "tag": "referral", "items": [ref(app, 2)]})
        found = client.get("/api/v1/applications", params={"tag": "REFERRAL"}).json()["items"]
    assert (nul.status_code, listed.status_code) == (422, 422)
    assert upper[0]["application"]["tags"] == ["referral"]  # type: ignore[index]
    assert lower[0]["outcome"] == "unchanged"
    assert [a["id"] for a in found] == [app["id"]]

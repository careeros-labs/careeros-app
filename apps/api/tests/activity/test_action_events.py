"""The action log: what a person did with jobs, written where it happens, private to the person,
never changed, in the export, and gone with the account (CO-FIT-04, CO-EVAL-03)."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
SEARCH = "/api/v1/jobs/search"
ROUND = {
    "round_type": "vendor_screen",
    "starts_at": "2027-03-16T10:00:00-05:00",
    "other_tz": "America/Chicago",
}


def fresh_email() -> str:
    return f"log-{uuid7().hex[-10:]}@example.com"


def me(client: TestClient) -> tuple[UUID, UUID]:
    found = client.get("/api/v1/me").json()
    return UUID(found["id"]), UUID(found["workspace_id"])


def logged(admin_db: str, user_id: UUID) -> list[dict[str, Any]]:
    with psycopg.connect(admin_db) as conn, conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            "SELECT actor, type, job_id, application_id, data FROM action_events"
            " WHERE user_id = %s ORDER BY id",
            (user_id,),
        )
        return cur.fetchall()


@contextmanager
def as_app(user_id: UUID, workspace_id: UUID) -> Iterator[psycopg.Connection]:
    """A careeros_app connection scoped to this person, like a request's."""
    with psycopg.connect(as_role("careeros_app")) as conn:
        conn.execute(
            "SELECT set_config('app.user_id', %s, false),"
            " set_config('app.workspace_id', %s, false)",
            (str(user_id), str(workspace_id)),
        )
        yield conn


def ids(client: TestClient, marker: str, **params: str) -> dict[str, str]:
    items = client.get(SEARCH, params={"q": marker, **params}).json()["items"]
    return {item["title"].split(" zq")[0]: item["id"] for item in items}


async def test_co_fit_04_each_job_action_is_logged_where_it_happens(
    admin_db: str, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        jobs = ids(client, marker)
        java, react = jobs["Java Developer"], jobs["React Engineer"]
        client.get(f"/api/v1/jobs/{java}")
        client.get(f"/api/v1/jobs/{java}")  # a refetch is not a second open
        app = client.post("/api/v1/applications", json={"job_id": java}).json()
        client.post("/api/v1/applications", json={"job_id": java})  # saved already
        path = f"/api/v1/applications/{app['id']}"
        moved = client.patch(path, json={"stage": "applied"}, headers={"If-Match": '"1"'})
        assert moved.status_code == 200, moved.text
        client.post(f"{path}/events", json={"type": "note", "note": "Called Sam."})
        client.post(f"{path}/events", json={"type": "reply_received"})
        assert client.post(f"{path}/rounds", json=ROUND).status_code == 201
        client.post(f"/api/v1/jobs/{react}/pass", json={"reason": "no_c2c", "note": "Private"})
    rows = logged(admin_db, user_id)
    assert [r["type"] for r in rows] == [
        *["job.impression"] * 3,
        "job.open",
        "job.save",
        "app.applied",
        "app.reply",
        "interview.scheduled",
        "job.pass",
    ]
    assert {r["actor"] for r in rows} == {"user"}
    after = rows[3:]
    assert [str(r["job_id"]) for r in after] == [java] * 5 + [react]
    assert [str(r["application_id"]) for r in after[1:5]] == [app["id"]] * 4
    # The reason only: the note stays in the person's own pass, not in the log.
    assert after[-1]["data"] == {"reason": "no_c2c"}


async def test_co_eval_03_impressions_are_every_page_with_positions_and_capped(
    admin_db: str,
    ingest_pool: AsyncConnectionPool,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        first = client.get(SEARCH, params={"q": marker, "limit": 2}).json()
        cursor = first["next_cursor"]
        second = client.get(SEARCH, params={"q": marker, "limit": 2, "cursor": cursor}).json()
        shown = [item["id"] for item in first["items"] + second["items"]]
        monkeypatch.setattr(activity, "IMPRESSIONS_PER_DAY", 3)
        client.get(SEARCH, params={"q": marker})  # over the day's cap: not logged
    rows = logged(admin_db, user_id)
    assert [(str(r["job_id"]), r["data"]) for r in rows] == [
        (shown[0], {"list": "search", "position": 1}),
        (shown[1], {"list": "search", "position": 2}),
        (shown[2], {"list": "search", "position": 3}),  # page 2 goes on from page 1
    ]


async def test_co_eval_03_a_page_link_from_before_positions_is_not_logged(
    admin_db: str, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        first = client.get(SEARCH, params={"q": marker, "limit": 2}).json()
        old = write_cursor(*read_cursor(first["next_cursor"]))  # no count of jobs before it
        second = client.get(SEARCH, params={"q": marker, "limit": 2, "cursor": old})
    assert second.status_code == 200
    assert len(logged(admin_db, user_id)) == 2  # the position is unknown, so page 2 is not logged


@pytest.mark.parametrize("before", [10_001, 2**40, 50])
async def test_co_eval_03_a_made_up_count_in_a_page_link_is_not_logged(
    admin_db: str, ingest_pool: AsyncConnectionPool, world: World, before: int
) -> None:
    """Over 10 000, or more rows than the search has: the place is not believable, so no row."""
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        first = client.get(SEARCH, params={"q": marker, "limit": 2}).json()
        made_up = write_cursor(*read_cursor(first["next_cursor"]), shown=before)
        second = client.get(SEARCH, params={"q": marker, "limit": 2, "cursor": made_up})
        ranking = client.get("/api/v1/insights/ranking")
    assert (second.status_code, ranking.status_code) == (200, 200)
    assert len(logged(admin_db, user_id)) == 2  # page 1 only


async def test_co_fit_04_the_log_is_private_and_never_changed(
    admin_db: str, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
        client.get(SEARCH, params={"q": marker})
    meera = (world.meera.user_id, world.meera.workspace_id)
    with as_app(*meera) as conn:
        seen = conn.execute("SELECT count(*) FROM action_events WHERE user_id = %s", (user_id,))
        assert seen.fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE action_events SET type = 'job.open'")
    with as_app(user_id, workspace_id) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM action_events")
    # Row-level security refuses a row for another person.
    with as_app(*meera) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO action_events (workspace_id, user_id, type) VALUES (%s, %s, 'job.open')",
            (workspace_id, user_id),
        )


async def test_co_fit_04_the_export_holds_the_log(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
        job = ids(client, marker)["Data Analyst"]
        client.post(f"/api/v1/jobs/{job}/pass", json={"reason": "too_senior"})
    who = Principal(user_id, workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    passes = [e for e in data["activity"] if e["type"] == "job.pass"]
    assert [(e["job_id"], e["data"]) for e in passes] == [(job, {"reason": "too_senior"})]
    assert {"actor", "occurred_at", "application_id"} <= set(passes[0])

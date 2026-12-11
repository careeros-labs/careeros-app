"""Evidence counters for the apply task (CO-AUTO-03, CO-AUTO-04), read-only: a run is clean when
you marked it submitted, never undid a skip of it, and saved none of its review answers between
prepare and submit. An edit or an undo resets the clean streak; two in 7 days would drop a level.
Nothing moves above L1 until the owner decides (D34). Fictional people only."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import GOOD, RUNS, careful, fresh_email, post_jobs, prepare, wants
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

URL = "/api/v1/autopilot/evidence"


def submit(client: TestClient, run: dict[str, Any], version: int = 1) -> None:
    done = client.patch(
        f"{RUNS}/{run['id']}", json={"state": "submitted"}, headers={"If-Match": f'"{version}"'}
    )
    assert done.status_code == 200, done.text


def skip_and_undo(client: TestClient, run: dict[str, Any]) -> None:
    skipped = client.patch(
        f"{RUNS}/{run['id']}", json={"state": "skipped"}, headers={"If-Match": '"1"'}
    )
    assert skipped.status_code == 200, skipped.text
    back = client.post(f"{RUNS}/{run['id']}/undo-skip", headers={"If-Match": '"2"'})
    assert back.status_code == 200, back.text


def apply_task(client: TestClient) -> Any:
    body = client.get(URL).json()
    (task,) = [t for t in body["tasks"] if t["task"] == "apply"]
    return body, task


# Older than other tests' "now" jobs, so they do not crowd the newest-500 windows (bridge_work).
WEEK_AGO = datetime.now(UTC) - timedelta(days=7)


async def ready_runs(ingest_pool: AsyncConnectionPool, client: TestClient, n: int) -> list[Any]:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool, marker, "Example Bank", {f"j{i}": GOOD for i in range(n)}, seen=WEEK_AGO
    )
    wants(client, marker)
    careful(client, daily_cap=10, company_cap=10)
    items: list[Any] = prepare(client)["items"]
    return items


def test_co_auto_03_evidence_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401


async def test_co_auto_03_clean_runs_count_toward_30_and_nothing_moves(
    ingest_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        runs = await ready_runs(ingest_pool, client, 3)
        for run in runs[:2]:
            submit(client, run)
        body, task = apply_task(client)
        settings = client.get("/api/v1/autopilot/settings").json()
    assert (task["submitted"], task["clean"], task["edited"], task["undone"]) == (2, 2, 0, 0)
    assert (task["clean_in_a_row"], task["needed"]) == (2, 30)
    assert task["text"] == "2 of 30 clean in a row · 0 edited · 0 undone"
    assert task["would_drop"] is None
    assert body["note"] == "Nothing moves above L1 until the owner decides."
    assert settings["mode"] == "careful"


async def test_co_auto_03_an_answer_saved_after_prepare_is_an_edit_and_resets_the_streak(
    ingest_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        first, second = await ready_runs(ingest_pool, client, 2)
        submit(client, first)
        profile = client.get("/api/v1/profiles").json()[0]
        saved = client.put(
            f"/api/v1/profiles/{profile['id']}/answers/desired_rate", json={"answer": "$85/hr"}
        )
        assert saved.status_code == 200, saved.text
        submit(client, second)
        _, task = apply_task(client)
    assert (task["submitted"], task["clean"], task["edited"]) == (2, 1, 1)
    assert task["clean_in_a_row"] == 0


async def test_co_auto_04_an_undone_skip_is_not_clean_and_writes_one_log_row(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        (run,) = await ready_runs(ingest_pool, client, 1)
        skip_and_undo(client, run)
        submit(client, run, version=3)
        _, task = apply_task(client)
    with psycopg.connect(admin_db) as conn:
        logged = conn.execute(
            "SELECT count(*) FROM action_events WHERE type = 'autopilot.undo_skip'"
            " AND data->>'run_id' = %s",
            (run["id"],),
        ).fetchone()
    assert logged == (1,)
    assert (task["submitted"], task["clean"], task["undone"], task["clean_in_a_row"]) == (
        1,
        0,
        1,
        0,
    )


async def test_co_auto_04_two_problems_in_7_days_would_drop_a_level_but_nothing_changes(
    ingest_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        first, second = await ready_runs(ingest_pool, client, 2)
        skip_and_undo(client, first)
        skip_and_undo(client, second)
        _, task = apply_task(client)
        settings = client.get("/api/v1/autopilot/settings").json()
    assert (
        task["would_drop"] == "Would drop one level: 2 runs needed you to undo or edit this week."
    )
    assert settings["mode"] == "careful"


def test_h7_another_persons_runs_never_count(world: object) -> None:
    with signed_in_client(fresh_email()) as client:
        _, task = apply_task(client)
    assert (task["submitted"], task["clean"], task["edited"], task["undone"]) == (0, 0, 0, 0)

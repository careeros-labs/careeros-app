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

from careeros_api.autopilot.service import _apply_evidence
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


def test_co_auto_04_two_problems_in_7_days_say_they_would_drop_a_level() -> None:
    """The counter text itself (the drop is applied on read; see the next tests)."""
    now = datetime.now(UTC)
    runs = [
        {
            "state": "skipped",
            "created_at": now,
            "updated_at": now,
            "edited": False,
            "undone_at": now - timedelta(hours=h),
        }
        for h in (1, 2)
    ]
    task = _apply_evidence(runs, now)
    assert task.would_drop == "Would drop one level: 2 runs needed you to undo or edit this week."
    assert _apply_evidence(runs, now, since=now - timedelta(minutes=30)).would_drop is None


def test_h7_another_persons_runs_never_count(world: object) -> None:
    with signed_in_client(fresh_email()) as client:
        _, task = apply_task(client)
    assert (task["submitted"], task["clean"], task["edited"], task["undone"]) == (0, 0, 0, 0)


LEVELS = "/api/v1/autopilot/levels"
APPLY = "apply_greenhouse_lever_ashby"


def apply_level(client: TestClient) -> Any:
    (row,) = [t for t in client.get(LEVELS).json()["tasks"] if t["task"] == APPLY]
    return row


async def test_co_auto_04_two_problems_in_7_days_drop_one_level_once_with_a_reason(
    ingest_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        first, second = await ready_runs(ingest_pool, client, 2)
        assert apply_level(client)["level"] == 1
        skip_and_undo(client, first)
        assert apply_level(client)["level"] == 1  # one undo only resets the streak
        skip_and_undo(client, second)
        dropped = apply_level(client)
        assert apply_level(client)["level"] == 0  # a second read drops nothing more
        client.get(URL)
        again = apply_level(client)
        assert client.put(f"{LEVELS}/{APPLY}", json={"level": 1}).status_code == 200
        back = apply_level(client)
        _, task = apply_task(client)
    assert dropped["level"] == 0
    assert (
        dropped["dropped_reason"] == "Dropped to L0: 2 runs needed you to undo or edit this week."
    )
    assert dropped["dropped_at"] is not None
    assert again["dropped_at"] == dropped["dropped_at"]
    # The person raised it again: the same two events never drop it a second time.
    assert (back["level"], back["dropped_reason"]) == (1, None)
    assert task["would_drop"] is None


async def test_co_auto_04_unused_for_30_days_drops_one_level(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        (run,) = await ready_runs(ingest_pool, client, 1)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE autopilot_runs SET created_at = now() - interval '40 days' WHERE id = %s",
                (run["id"],),
            )
        row = apply_level(client)
        again = apply_level(client)
    assert (row["level"], row["dropped_reason"]) == (0, "Dropped to L0: not used for 30 days.")
    assert again["dropped_at"] == row["dropped_at"]
    assert again["level"] == 0


async def test_co_auto_04_a_level_set_by_hand_counts_as_use(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        (run,) = await ready_runs(ingest_pool, client, 1)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE autopilot_runs SET created_at = now() - interval '40 days' WHERE id = %s",
                (run["id"],),
            )
        assert apply_level(client)["level"] == 0
        with psycopg.connect(admin_db, autocommit=True) as conn:  # that drop was 31 days ago
            conn.execute(
                "UPDATE autonomy_levels SET dropped_at = now() - interval '31 days',"
                " updated_at = now() - interval '31 days' WHERE task = %s"
                " AND user_id = (SELECT user_id FROM autopilot_runs WHERE id = %s)",
                (APPLY, run["id"]),
            )
        assert client.put(f"{LEVELS}/{APPLY}", json={"level": 1}).status_code == 200
        row = apply_level(client)
    assert (row["level"], row["dropped_reason"]) == (1, None)


def test_co_auto_04_one_run_undone_then_sent_with_an_edit_counts_once() -> None:
    now = datetime.now(UTC)
    run = {
        "state": "submitted",
        "created_at": now - timedelta(hours=3),
        "updated_at": now,
        "edited": True,
        "edited_at": now - timedelta(minutes=30),
        "undone_at": now - timedelta(hours=1),
    }
    assert _apply_evidence([run], now).would_drop is None


def test_co_auto_04_an_edit_is_dated_by_the_saved_answer_not_the_last_change() -> None:
    now = datetime.now(UTC)
    runs = finished(now, 2, edited=2)
    for run in runs:
        run["updated_at"] = now  # a later change to the run moved updated_at
    assert _apply_evidence(runs, now).would_drop is None


async def test_co_auto_04_a_level_already_at_zero_is_not_dropped_further(
    ingest_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        first, second = await ready_runs(ingest_pool, client, 2)
        assert client.put(f"{LEVELS}/{APPLY}", json={"level": 0}).status_code == 200
        skip_and_undo(client, first)
        skip_and_undo(client, second)
        row = apply_level(client)
    assert (row["level"], row["dropped_reason"], row["dropped_at"]) == (0, None, None)


def finished(now: datetime, n: int, edited: int, days_ago: int = 20) -> list[dict[str, Any]]:
    """n submitted runs, the first `edited` of them edited, all older than the 7-day window."""
    return [
        {
            "state": "submitted",
            "created_at": now - timedelta(days=days_ago, hours=n - i),
            "updated_at": now - timedelta(days=days_ago, hours=n - i),
            "edited": i < edited,
            "edited_at": now - timedelta(days=days_ago, hours=n - i) if i < edited else None,
            "undone_at": None,
        }
        for i in range(n)
    ]


def test_co_auto_08_under_70_percent_unedited_of_last_20_would_drop_a_level() -> None:
    now = datetime.now(UTC)
    task = _apply_evidence(finished(now, 20, edited=8), now)
    assert task.would_drop == (
        "Would drop one level: only 12 of your last 20 were sent without changes."
    )


def test_co_auto_08_70_percent_or_fewer_than_20_runs_does_not_fire() -> None:
    now = datetime.now(UTC)
    assert _apply_evidence(finished(now, 20, edited=6), now).would_drop is None  # 14 of 20
    assert _apply_evidence(finished(now, 19, edited=19), now).would_drop is None
    old = finished(now, 25, edited=0)  # only the last 20 count: 5 old edited ones fall away
    for run in old[:5]:
        run["edited"], run["edited_at"] = True, run["updated_at"]
    assert _apply_evidence(old, now).would_drop is None


def test_co_auto_08_runs_before_the_last_drop_do_not_count_and_undo_edit_rule_goes_first() -> None:
    now = datetime.now(UTC)
    runs = finished(now, 20, edited=8)
    assert _apply_evidence(runs, now, since=now - timedelta(days=1)).would_drop is None
    runs[0]["undone_at"] = now - timedelta(hours=1)
    runs[1]["undone_at"] = now - timedelta(hours=2)
    assert "undo or edit this week" in (_apply_evidence(runs, now).would_drop or "")

"""AI use: the person can pause AI, a monthly cap stops runs, and GET /usage shows plain counts
and dates (never credits or money). The model is always a fake here."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest

from careeros_api.platform.worker import queue
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_cover_letter import start as start_letter
from tests.tailor.test_tailoring import GOOD, KEY, FakeModel, fake, setup, start, work

pytestmark = pytest.mark.anyio


def _starts() -> tuple[datetime, datetime, datetime]:
    """Start of today (UTC), start of tomorrow and the 1st of next month."""
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    return day, day + timedelta(days=1), (month + timedelta(days=32)).replace(day=1)


async def test_k4_pause_blocks_tailoring_before_any_ai_call_and_unpause_works(
    pools: Any, world: World
) -> None:
    model = fake(GOOD)
    await work(pools[1], pools[2], fake(GOOD))  # other tests' waiting runs, so only ours is left
    with signed_in_client("arjun.ai@example.com", **KEY) as client:
        s = await setup(client, pools[0])
        queued = [start(client, s).json()["task_id"], start_letter(client, s).json()["task_id"]]
        paused = client.patch("/api/v1/usage", json={"ai_paused": True})
        refused = [start(client, s), start_letter(client, s)]
        # Runs that waited in the queue are not done while AI is paused.
        await work(pools[1], pools[2], model)
        tasks = [client.get(f"/api/v1/tasks/{q}").json() for q in queued]
        resumed = client.patch("/api/v1/usage", json={"ai_paused": False})
        again = start(client, s)
        await work(pools[1], pools[2], model)
        done = client.get(f"/api/v1/tasks/{again.json()['task_id']}").json()
    assert (paused.status_code, paused.json()["ai_paused"]) == (200, True)
    assert [(r.status_code, r.json()["error"]["code"]) for r in refused] == [(409, "ai_paused")] * 2
    assert [(t["kind"], t["state"], t["error"]["code"]) for t in tasks] == [
        ("tailor", "failed", "ai_paused"),
        ("cover_letter", "failed", "ai_paused"),
    ]
    assert (resumed.status_code, resumed.json()["ai_paused"]) == (200, False)
    assert (again.status_code, done["state"]) == (202, "succeeded")
    assert len(model.calls) == 2  # only the run after the pause ended: one draft, one check


async def test_k4_monthly_cap_refuses_the_next_run_until_the_first_of_next_month(
    pools: Any, world: World
) -> None:
    caps: dict[str, Any] = {"limit_ai_runs_per_month": 2, "limit_tailorings_per_day": 10}
    with signed_in_client("sam.ai@example.com", **caps, **KEY) as client:
        s = await setup(client, pools[0])
        first, second, third = start(client, s), start(client, s), start(client, s)
    assert [first.status_code, second.status_code] == [202, 202]
    assert (third.status_code, third.json()["error"]["code"]) == (429, "usage_limit_reached")
    resets_at = datetime.fromisoformat(third.json()["error"]["details"]["resets_at"])
    assert resets_at == _starts()[2]
    assert int(third.headers["Retry-After"]) > 0


async def test_k4_usage_counts_only_the_persons_own_runs_today_and_this_month(
    pools: Any, world: World, admin_db: str
) -> None:
    caps: dict[str, Any] = {"limit_ai_runs_per_month": 50, "limit_tailorings_per_day": 4}
    with signed_in_client("priya.ai@example.com", **caps, **KEY) as client:
        s = await setup(client, pools[0])
        me = client.get("/api/v1/me").json()
        assert [start(client, s).status_code for _ in range(2)] == [202, 202]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            # Someone else's run in the same workspace, and Priya's own run from last month.
            email = f"lina.{uuid7().hex}@example.com"
            other = conn.execute(
                "INSERT INTO users (email) VALUES (%s) RETURNING id", (email,)
            ).fetchone()
            assert other is not None
            row = "INSERT INTO tailor_runs (workspace_id, user_id, job_id, resume_id, kind,"
            row += " strength, idempotency_key, created_at) VALUES (%s, %s, %s, %s, 'tailor',"
            row += " 'honest', %s, %s)"
            ws, job = me["workspace_id"], s.job_id
            conn.execute(row, (ws, other[0], job, uuid7(), uuid7(), datetime.now(UTC)))
            old = _starts()[0].replace(day=1) - timedelta(days=1)
            conn.execute(row, (ws, me["id"], job, uuid7(), uuid7(), old))
        usage = client.get("/api/v1/usage")
    _, tomorrow, next_month = _starts()
    assert usage.status_code == 200
    body = usage.json()
    assert body["ai_paused"] is False
    assert [(i["feature"], i["period"], i["used"], i["limit"]) for i in body["items"]] == [
        ("tailor", "day", 2, 4),
        ("tailor", "month", 2, 50),
    ]
    resets = [datetime.fromisoformat(i["resets_at"]) for i in body["items"]]
    assert resets == [tomorrow, next_month]
    assert not {"credits", "cost", "tokens"} & set(body["items"][0])


def test_k4_usage_needs_a_session_and_pausing_needs_csrf(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        token = client.headers.pop("X-CSRF-Token")
        no_csrf = client.patch("/api/v1/usage", json={"ai_paused": True})
        client.headers["X-CSRF-Token"] = token
        bad = client.patch("/api/v1/usage", json={"ai_paused": "yes please", "x": 1})
        client.cookies.clear()
        no_session = [client.get("/api/v1/usage"), client.patch("/api/v1/usage", json={})]
    assert (no_csrf.status_code, no_csrf.json()["error"]["code"]) == (403, "csrf_failed")
    assert bad.status_code == 422
    assert [a.status_code for a in no_session] == [401, 401]


async def test_k4_a_start_that_fails_after_the_limit_check_uses_no_daily_slot(
    pools: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = queue.enqueue
    tries: list[int] = []

    async def queue_down_once(*args: Any) -> None:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("queue is down")
        await real(*args)

    monkeypatch.setattr(queue, "enqueue", queue_down_once)
    with signed_in_client("arjun.queue@example.com", limit_tailorings_per_day=1, **KEY) as client:
        s = await setup(client, pools[0])
        with pytest.raises(RuntimeError):
            start(client, s)
        after = start(client, s)
        usage = client.get("/api/v1/usage").json()
        refused = start(client, s)
    assert after.status_code == 202
    assert usage["items"][0]["used"] == 1
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "usage_limit_reached")
    resets_at = datetime.fromisoformat(refused.json()["error"]["details"]["resets_at"])
    assert resets_at == _starts()[1]
    assert int(refused.headers["Retry-After"]) > 0


async def test_k4_runs_stopped_before_the_ai_was_called_do_not_count(
    pools: Any, world: World, admin_db: str
) -> None:
    await work(pools[1], pools[2], fake(GOOD))  # other tests' waiting runs, so only ours is left
    with signed_in_client("sam.pause@example.com", **KEY) as client:
        s = await setup(client, pools[0])
        assert [start(client, s).status_code for _ in range(3)] == [202] * 3
        client.patch("/api/v1/usage", json={"ai_paused": True})
        await work(pools[1], pools[2], fake(GOOD))
        client.patch("/api/v1/usage", json={"ai_paused": False})
        # The AI was called here, so a failed answer still counts.
        assert start(client, s).status_code == 202
        await work(pools[1], pools[2], FakeModel(draft="not json"))
        items = client.get("/api/v1/usage").json()["items"]
        # A failed run with no code may have called the AI, so it counts too.
        me = client.get("/api/v1/me").json()["id"]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE tailor_runs SET error_code = NULL WHERE id = (SELECT id FROM tailor_runs"
                " WHERE user_id = %s AND error_code = 'ai_paused' LIMIT 1)",
                (me,),
            )
        no_code = client.get("/api/v1/usage").json()["items"]
    assert [(i["period"], i["used"]) for i in items] == [("day", 1), ("month", 1)]
    assert [(i["period"], i["used"]) for i in no_code] == [("day", 2), ("month", 2)]

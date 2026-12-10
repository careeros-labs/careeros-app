"""Run plan preview and progress (CO-UX-14): before Prepare, the plan says which jobs, why each
(its fit), which are skipped or wait and why, the cap left and the time it takes, and makes
nothing. After it, the batch's progress is the true state of its runs; Undo batch cancels it.
Fictional people only."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4, uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import GOOD, RUNS, careful, fresh_email, post_jobs, prepare, wants
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

PLAN = "/api/v1/autopilot/runs/prepare/plan"


def batch(key: str) -> str:
    return f"/api/v1/autopilot/batches/{key}"


# Posted a month ago (Prepare is set to take 45 days), so these never push other tests' recent
# jobs out of a "newest N" list (bridge work reads the newest 500), as in test_prepare_selected.
AGE = {"max_age_days": 45}


async def two_companies(ingest_pool: AsyncConnectionPool) -> str:
    marker = f"zq{uuid7().hex[-10:]}"
    month_ago = datetime.now(UTC) - timedelta(days=30)
    bank = {
        "one": GOOD,
        "two": GOOD,
        "three": GOOD,
        "scam": f"{GOOD} You must pay a fee of $50 for the starter kit.",
        "fulltime": "W2 only.",
    }
    await post_jobs(ingest_pool, marker, "Example Bank", bank, month_ago)
    await post_jobs(ingest_pool, marker, "Lina Labs", {"four": GOOD, "five": GOOD}, month_ago)
    return marker


def by_will(body: dict[str, Any]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for item in body["items"]:
        found.setdefault(item["will"], []).append(item["job"]["title"].split()[-1])
    return {will: sorted(names) for will, names in found.items()}


def test_co_ux_14_plan_and_progress_need_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(PLAN).status_code == 401
        assert client.get(batch(str(uuid4()))).status_code == 401


async def test_co_ux_14_the_plan_says_what_prepare_will_do_and_makes_nothing(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = await two_companies(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=4, company_cap=2, tax_terms=["c2c"], **AGE)
        plan = client.get(PLAN).json()
        assert client.get(RUNS).json()["items"] == []  # a plan makes nothing
        made = prepare(client)["items"]
    wills = by_will(plan)
    assert len(wills["prepare"]) == 4  # 4 a day: 2 from each company
    assert wills["skip"] == ["scam"]
    assert len(wills["wait"]) == 1  # a third Example Bank job waits for another day
    (waiting,) = [i for i in plan["items"] if i["will"] == "wait"]
    assert waiting["reason"].endswith("This one waits for another day.")
    assert all(i["fit"]["label"] in ("excellent", "good") for i in plan["items"])
    assert (plan["left_today"], plan["daily_cap"], plan["company_cap"]) == (4, 4, 2)
    assert plan["not_matching"] >= 1  # "W2 only.", and other tests' recent Keeper jobs
    assert plan["stopped"] is None
    assert plan["message"] == (
        "I will prepare 4 jobs · skip 1 for your safety · 1 waits for another day ·"
        " nothing is sent: you submit each one yourself."
    )
    assert plan["takes"].startswith("A few seconds")
    # What Prepare made is exactly what the plan said.
    planned = Counter(
        i["job"]["id"] for i in plan["items"] if i["will"] in ("prepare", "needs_you", "skip")
    )
    assert Counter(run["job"]["id"] for run in made) == planned


async def test_co_ux_14_a_stopped_autopilot_plans_nothing_and_says_why(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = await two_companies(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        plan = client.get(PLAN).json()  # Autopilot starts off
    assert (plan["items"], plan["stopped"]) == ([], "off")
    assert plan["message"] == "Autopilot is off. Turn on Careful mode to prepare a list."


async def test_co_ux_14_progress_is_the_true_state_of_the_batch_and_undo_cancels_it(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = await two_companies(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=4, company_cap=2, tax_terms=["c2c"], **AGE)
        key = str(uuid4())
        run = next(r for r in prepare(client, key)["items"] if r["state"] == "ready_for_you")
        start = client.get(batch(key)).json()
        sent = client.patch(
            f"{RUNS}/{run['id']}", json={"state": "submitted"}, headers={"If-Match": '"1"'}
        )
        assert sent.status_code == 200, sent.text
        middle = client.get(batch(key)).json()
        assert client.post(f"/api/v1/autopilot/batches/{key}/undo").status_code == 200
        end = client.get(batch(key)).json()
        assert client.get(batch(str(uuid4()))).status_code == 404
    with signed_in_client(fresh_email()) as other:
        assert other.get(batch(key)).status_code == 404  # another person's batch
    counts = [
        (b["total"], b["waiting"], b["submitted"], b["skipped"]) for b in (start, middle, end)
    ]
    assert counts == [(5, 4, 0, 1), (5, 3, 1, 1), (5, 0, 1, 4)]
    assert (
        middle["text"] == "1 sent · 3 waiting for you · 1 skipped. Nothing runs in the background."
    )
    assert start["prepared_at"] == middle["prepared_at"]

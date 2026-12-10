"""CO-APP-06: prepare several chosen jobs at once. A preview first says what happens to each;
the person types the count to confirm; nothing is ever submitted (each waits in the review
list); the daily cap holds; and the whole batch can be undone while nothing was sent."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import GOOD, careful, fresh_email, wants
from tests.autopilot.test_runs import post_jobs as post_new_jobs
from tests.support.client import signed_in_client


async def post_jobs(
    ingest_pool: AsyncConnectionPool, marker: str, company: str, texts: dict[str, str]
) -> None:
    """A hand-picked batch ignores a job's age, so these are posted a month ago: they never push
    other tests' recent jobs out of a "newest N" list (bridge work reads the newest 500)."""
    month_ago = datetime.now(UTC) - timedelta(days=30)
    await post_new_jobs(ingest_pool, marker, company, texts, posted_at=month_ago)


pytestmark = pytest.mark.anyio

PREVIEW = "/api/v1/autopilot/runs/prepare-selected/preview"
PREPARE = "/api/v1/autopilot/runs/prepare-selected"
RUNS = "/api/v1/autopilot/runs"


def job_ids(client: TestClient, marker: str) -> dict[str, str]:
    items = client.get("/api/v1/jobs/search", params={"q": marker, "limit": 50}).json()["items"]
    return {job["title"].split()[-1]: job["id"] for job in items}


def preview(client: TestClient, ids: list[str]) -> dict[str, Any]:
    answer = client.post(PREVIEW, json={"job_ids": ids})
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def prepare(client: TestClient, ids: list[str], typed: int, key: str) -> Any:
    return client.post(
        PREPARE, json={"job_ids": ids, "typed_count": typed}, headers={"Idempotency-Key": key}
    )


def will(body: dict[str, Any]) -> dict[str, str]:
    return {item["job"]["title"].split()[-1]: item["will"] for item in body["items"]}


async def test_co_app_06_preview_says_what_happens_to_each_and_the_count_to_type(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {
            "one": GOOD,
            "two": GOOD,
            "scam": f"{GOOD} You must pay a fee of $50 for the starter kit.",
            "legal": f"{GOOD} Active Secret clearance required.",
        },
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        ids = job_ids(client, marker)
        body = preview(client, list(ids.values()))
        runs = client.get(RUNS).json()
    assert will(body) == {
        "one": "prepare",
        "two": "prepare",
        "legal": "needs_you",
        "scam": "skip",
    }
    assert body["to_type"] == 3  # the skipped one is never counted
    assert runs["items"] == []  # a preview makes nothing


async def test_co_app_06_only_the_typed_count_prepares_and_nothing_is_submitted(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        ids = list(job_ids(client, marker).values())
        wrong = prepare(client, ids, 3, str(uuid4()))
        none_yet = client.get(RUNS).json()["items"]
        key = str(uuid4())
        made = prepare(client, ids, 2, key)
        again = prepare(client, ids, 2, key)
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "count_mismatch"
    assert none_yet == []
    assert made.status_code == 200, made.text
    states = sorted(item["state"] for item in made.json()["items"])
    assert states == ["ready_for_you", "ready_for_you"]  # waiting for the person, never sent
    assert {i["id"] for i in again.json()["items"]} == {i["id"] for i in made.json()["items"]}


async def test_co_app_06_at_most_10_per_batch_and_the_daily_cap_holds(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    await post_jobs(ingest_pool, marker, "Lina Labs", {"three": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=2, company_cap=5)
        ids = job_ids(client, marker)
        eleven = client.post(PREVIEW, json={"job_ids": [str(uuid4()) for _ in range(11)]})
        body = preview(client, list(ids.values()))
    assert eleven.status_code == 422
    assert sorted(will(body).values()) == ["prepare", "prepare", "wait"]
    waiting = next(i for i in body["items"] if i["will"] == "wait")
    assert "at most 2 a day" in waiting["reason"]
    assert body["to_type"] == 2


async def test_co_app_06_jobs_already_in_the_list_are_skipped(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        ids = job_ids(client, marker)
        prepare(client, [ids["one"]], 1, str(uuid4()))
        body = preview(client, list(ids.values()))
    assert will(body) == {"one": "skip", "two": "prepare"}
    assert "already in your review list" in body["items"][0]["reason"].lower() or any(
        "already in your review list" in i["reason"].lower() for i in body["items"]
    )


async def test_co_app_06_a_pause_stops_the_batch_and_says_why(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
        paused = client.post("/api/v1/autopilot/pause", json={"until": tomorrow})
        assert paused.status_code == 200, paused.text
        body = preview(client, list(job_ids(client, marker).values()))
    assert body["stopped"] == "paused"
    assert body["to_type"] == 0


async def test_co_app_06_undo_takes_back_the_batch_but_never_a_submitted_run(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        ids = list(job_ids(client, marker).values())
        key = str(uuid4())
        made = prepare(client, ids, 2, key).json()["items"]
        sent = made[0]
        client.patch(
            f"{RUNS}/{sent['id']}",
            json={"state": "submitted"},
            headers={"If-Match": f'"{sent["version"]}"'},
        )
        undone = client.post(f"/api/v1/autopilot/batches/{key}/undo")
        listed = {r["id"]: r for r in client.get(RUNS).json()["items"]}
        other = signed_in_client(fresh_email())
    assert undone.status_code == 200, undone.text
    # Never "nothing was sent" when one was: the message says what stays sent.
    assert undone.json()["message"] == "Took back 1 job. 1 was already sent and stays sent."
    assert listed[sent["id"]]["state"] == "submitted"  # sent is sent: never undone
    back = listed[made[1]["id"]]
    assert (back["state"], back["undoable"]) == ("skipped", True)
    with other as stranger:
        assert stranger.post(f"/api/v1/autopilot/batches/{key}/undo").status_code == 404


async def test_co_app_06_a_job_not_open_to_you_is_skipped_with_the_posting_s_words(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool, marker, "Example Bank", {"open": GOOD, "citizens": f"{GOOD} US citizens only."}
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        profile = client.get("/api/v1/profiles").json()[0]
        prefs = client.get(f"/api/v1/profiles/{profile['id']}/preferences").json()
        status = {"work_status": "green_card", "work_status_consent": True}
        saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs | status)
        assert saved.status_code == 200, saved.text
        body = preview(client, list(job_ids(client, marker).values()))
    assert will(body) == {"open": "prepare", "citizens": "skip"}
    citizens = next(i for i in body["items"] if i["will"] == "skip")
    # Never prepared, even when picked: the person can still open the job and apply by hand.
    assert citizens["reason"].startswith("Not open to you: “")
    assert "US citizens only" in citizens["reason"]
    assert body["to_type"] == 1


async def test_co_app_06_a_job_picked_again_says_what_happened_to_its_old_run(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD, "three": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        ids = job_ids(client, marker)
        key = str(uuid4())
        made = {
            r["job"]["title"].split()[-1]: r
            for r in prepare(client, list(ids.values()), 3, key).json()["items"]
        }
        one = made["one"]
        client.patch(
            f"{RUNS}/{one['id']}",
            json={"state": "submitted"},
            headers={"If-Match": f'"{one["version"]}"'},
        )
        client.post(f"/api/v1/autopilot/batches/{key}/undo")
        again = preview(client, [ids["one"], ids["two"]])
    reasons = {i["job"]["title"].split()[-1]: i["reason"] for i in again["items"]}
    assert will(again) == {"one": "skip", "two": "skip"}
    assert reasons["one"] == "Already prepared and sent."
    assert reasons["two"] == (
        "You skipped this before: undo the skip in the review list to bring it back."
    )


async def test_co_app_06_a_still_looking_stop_carries_its_flag(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        share = client.post(
            "/api/v1/me/bench-card/shares",
            json={"grantee": "Apex Staffing", "how": "copy", "fields": ["name"]},
        ).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE consents SET granted_at = %s WHERE id = %s",
                (datetime.now(UTC) - timedelta(days=15), share["id"]),
            )
        body = preview(client, list(job_ids(client, marker).values()))
    # The web can then show the same "I'm still looking" answer as plain Prepare.
    assert (body["stopped"], body["still_looking_due"]) == ("paused", True)

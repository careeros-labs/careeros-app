"""Supervised autopilot runs over the API: settings, Prepare, caps, pauses and the user's moves."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SETTINGS = "/api/v1/autopilot/settings"
PREPARE = "/api/v1/autopilot/runs/prepare"
RUNS = "/api/v1/autopilot/runs"
PAUSE = "/api/v1/autopilot/pause"
GOOD = "C2C only."


def fresh_email() -> str:
    return f"autopilot-{uuid7().hex[-10:]}@example.com"


async def post_jobs(
    ingest_pool: AsyncConnectionPool,
    marker: str,
    company: str,
    texts: dict[str, str],
    seen: datetime | None = None,
) -> None:
    """Remote contract jobs titled "<marker> Keeper <name>" at one company, seen `seen` (now)."""
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await repo.ensure_company(conn, f"{company} {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company_id, f"https://jobs.lever.co/{marker}-{company}"),
        )
        board = await cur.fetchone()
        assert board is not None
        jobs = [
            RawJob(
                source_job_id=f"{marker}-{name}",
                title=f"{marker} Keeper {name}",
                url=f"https://jobs.example.com/{marker}/{name}",
                apply_url=f"https://jobs.example.com/{marker}/{name}/apply",
                text=f"{marker}. {text}",
                workplace="remote",
                employment="Contract",
            )
            for name, text in texts.items()
        ]
        await repo.upsert_postings(
            conn,
            (board[0], company_id, f"lever-{marker}-{company}"),
            jobs,
            seen or datetime.now(UTC),
        )


def wants(client: TestClient, marker: str) -> None:
    profile = client.post("/api/v1/profiles", json={"name": "Keeper"}).json()
    prefs = {
        "titles": [f"{marker} Keeper"],
        "skills": [marker],
        "employment_types": ["contract"],
        "tax_terms": ["c2c"],
        "workplace": "remote_only",
    }
    saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
    assert saved.status_code == 200, saved.text


def careful(client: TestClient, **changes: Any) -> None:
    saved = client.put(SETTINGS, json={"mode": "careful", **changes})
    assert saved.status_code == 200, saved.text


def prepare(client: TestClient, key: str | None = None) -> dict[str, Any]:
    response = client.post(PREPARE, headers={"Idempotency-Key": key or str(uuid4())})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def names(items: list[dict[str, Any]]) -> list[str]:
    return sorted(item["job"]["title"].split()[-1] for item in items)


def test_co_app_04_every_autopilot_route_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        for method, path in (
            ("GET", SETTINGS),
            ("PUT", SETTINGS),
            ("POST", PREPARE),
            ("GET", RUNS),
            ("PATCH", f"{RUNS}/{uuid7()}"),
            ("POST", PAUSE),
        ):
            assert client.request(method, path, json={}).status_code == 401, (method, path)


def test_co_app_04_settings_start_off_with_the_defaults_and_save_per_person(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.get(SETTINGS).json()
        careful(client, daily_cap=3, min_fit="excellent", tax_terms=["c2c"])
        saved = client.get(SETTINGS).json()
        too_many = client.put(SETTINGS, json={"daily_cap": 21})
        unknown = client.put(SETTINGS, json={"mode": "auto_submit"})
    with signed_in_client(fresh_email()) as other:
        others = other.get(SETTINGS).json()
    assert first == {
        "mode": "off",
        "daily_cap": 5,
        "company_cap": 2,
        "max_age_days": 14,
        "min_fit": "good",
        "tax_terms": [],
        "pause_until": None,
        "review_direct": True,
        "review_vendor_submitted": True,
        "review_auto_prepared": True,
        "paused": False,
        "still_looking_due": False,
    }
    assert saved | {"daily_cap": 5, "min_fit": "good", "tax_terms": []} == first | {
        "mode": "careful"
    }
    assert saved["daily_cap"] == 3
    assert too_many.status_code == 422
    assert unknown.status_code == 422
    assert others == first


def test_co_app_06_prepare_needs_an_idempotency_key_and_says_why_when_off(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        missing = client.post(PREPARE)
        off = prepare(client)
        careful(client)
        no_profile = prepare(client)
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "idempotency_key_required"
    assert off["items"] == []
    assert off["stopped"] == "off"
    assert "Careful" in off["message"]
    assert no_profile["stopped"] == "no_profile"


async def test_co_app_12_prepare_picks_eligible_jobs_within_caps_and_blocks_scams(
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
            "three": GOOD,
            "scam": f"{GOOD} You must pay a fee of $50 for the starter kit.",
            "legal": f"{GOOD} Active Secret clearance required.",
            "fulltime": "W2 only.",
        },
    )
    await post_jobs(ingest_pool, marker, "Lina Labs", {"four": GOOD, "five": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=4, company_cap=2, tax_terms=["c2c"])
        key = str(uuid4())
        first = prepare(client, key)
        again = prepare(client, key)
        more = prepare(client)
        listed = client.get(RUNS).json()
    made = first["items"]
    by_state = {s: [i for i in made if i["state"] == s] for s in ("ready_for_you", "needs_you")}
    skipped = [i for i in made if i["state"] == "skipped"]
    assert first["stopped"] is None
    # 4 a day, at most 2 at Example Bank; full-time W2 is not on the allow list.
    assert len(by_state["ready_for_you"]) + len(by_state["needs_you"]) == 4
    picked_bank = [
        i for i in by_state["ready_for_you"] + by_state["needs_you"] if "Example Bank" in str(i)
    ]
    assert len(picked_bank) == 2  # the rest are from Lina Labs
    assert names(skipped) == ["scam"]
    assert "possible scam" in skipped[0]["reason"]
    assert "Daily cap reached" in first["message"]
    assert {i["id"] for i in again["items"]} == {i["id"] for i in made}
    assert more["items"] == []
    assert listed["counts"]["skipped"] == 1
    assert sum(listed["counts"].values()) == 5
    assert all(item["state"] != "queued" for item in listed["items"])


async def test_co_app_07_a_legal_question_job_needs_you_and_others_are_ready(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {"legal": f"{GOOD} Active Secret clearance required.", "plain": GOOD},
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        made = prepare(client)["items"]
        ready = client.get(RUNS, params={"state": "ready_for_you"}).json()
        page = client.get(RUNS, params={"limit": 1}).json()
        rest = client.get(RUNS, params={"limit": 1, "cursor": page["next_cursor"]}).json()
    states = {item["job"]["title"].split()[-1]: item for item in made}
    assert states["legal"]["state"] == "needs_you"
    assert "security clearance" in states["legal"]["reason"]
    assert states["plain"]["state"] == "ready_for_you"
    assert states["plain"]["job"]["apply_url"].endswith("/plain/apply")
    assert [item["id"] for item in ready["items"]] == [states["plain"]["id"]]
    assert ready["counts"]["needs_you"] == 1
    assert {page["items"][0]["id"], rest["items"][0]["id"]} == {i["id"] for i in made}
    assert rest["next_cursor"] is None


async def test_co_app_09_applied_jobs_and_jobs_with_an_earlier_run_never_come_back(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {"applied": GOOD, "saved": GOOD, "failed": GOOD, "later": GOOD},
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=1, company_cap=5)
        items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        ids = {item["title"].split()[-1]: item["id"] for item in items}
        client.post("/api/v1/applications", json={"job_id": ids["saved"]})
        app = client.post("/api/v1/applications", json={"job_id": ids["applied"]}).json()
        moved = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "applied"},
            headers={"If-Match": '"1"'},
        )
        assert moved.status_code == 200, moved.text
        made: list[dict[str, Any]] = []
        for _ in range(3):
            made += prepare(client)["items"]
            # Move it out of the last 24 hours as failed: a run that may have reached the
            # employer is never prepared again on its own.
            with psycopg.connect(admin_db, autocommit=True) as conn:
                conn.execute(
                    "UPDATE autopilot_runs SET state = 'failed',"
                    " created_at = now() - interval '2 days' WHERE id = %s",
                    (made[-1]["id"],),
                )
        last = prepare(client)
    assert names(made) == ["failed", "later", "saved"]
    assert last["items"] == []


async def test_co_app_04_an_interview_within_48_hours_pauses_prepare(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        job_id = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"]
        app = client.post("/api/v1/applications", json={"job_id": job_id}).json()
        soon = datetime.now(UTC) + timedelta(hours=30)
        added = client.post(
            f"/api/v1/applications/{app['id']}/rounds",
            json={
                "round_type": "client_technical",
                "starts_at": soon.isoformat(),
                "other_tz": "America/Chicago",
            },
        )
        assert added.status_code == 201, added.text
        paused = prepare(client)
    assert paused["items"] == []
    assert paused["stopped"] == "interview_soon"
    assert "48 hours" in paused["message"]


async def test_co_app_04_pause_until_a_day_stops_prepare_and_null_ends_it(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        paused = client.post(PAUSE, json={"until": tomorrow})
        stopped = prepare(client)
        resumed = client.post(PAUSE, json={"until": None})
        went = prepare(client)
    assert paused.status_code == 200, paused.text
    assert paused.json()["paused"] is True
    assert paused.json()["mode"] == "careful"
    assert stopped["stopped"] == "paused"
    assert tomorrow in stopped["message"]
    assert resumed.json() | {"pause_until": None, "paused": False} == resumed.json()
    assert names(went["items"]) == ["one"]


async def test_co_app_07_only_the_user_marks_submitted_or_skipped_with_if_match(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        one, two = prepare(client)["items"]
        path = f"{RUNS}/{one['id']}"
        no_header = client.patch(path, json={"state": "submitted"})
        stale = client.patch(path, json={"state": "submitted"}, headers={"If-Match": '"9"'})
        back = client.patch(path, json={"state": "queued"}, headers={"If-Match": '"1"'})
        done = client.patch(path, json={"state": "submitted"}, headers={"If-Match": '"1"'})
        again = client.patch(path, json={"state": "skipped"}, headers={"If-Match": '"2"'})
        skip = client.patch(
            f"{RUNS}/{two['id']}",
            json={"state": "skipped", "reason": "Pay too low"},
            headers={"If-Match": '"1"'},
        )
        counts = client.get(RUNS).json()["counts"]
    assert no_header.status_code == 422
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "conflict"
    assert back.status_code == 422
    assert done.status_code == 200, done.text
    assert done.json()["state"] == "submitted"
    assert done.headers["ETag"] == '"2"'
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "run_closed"
    assert skip.json()["state"] == "skipped"
    assert "Pay too low" in skip.json()["reason"]
    assert counts["submitted"] == 1
    assert counts["skipped"] == 1


async def test_co_app_07_one_person_cannot_see_or_change_anothers_runs(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as ravi:
        wants(ravi, marker)
        careful(ravi)
        key = str(uuid4())
        run = prepare(ravi, key)["items"][0]
    with signed_in_client(fresh_email()) as meera:
        listed = meera.get(RUNS, params={"limit": 100}).json()
        changed = meera.patch(
            f"{RUNS}/{run['id']}", json={"state": "skipped"}, headers={"If-Match": '"1"'}
        )
        replay = meera.post(PREPARE, headers={"Idempotency-Key": key}).json()
        me = meera.get("/api/v1/me").json()
    # Even a query that forgets its WHERE sees none of another workspace's rows.
    scope = {"user_id": UUID(me["id"]), "workspace_id": UUID(me["workspace_id"])}
    async with scoped_tx(app_pool, **scope) as conn:
        for table in ("autopilot_runs", "autopilot_settings"):
            cur = await conn.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
            )
            assert await cur.fetchone() == (0,), table
    assert run["id"] not in [item["id"] for item in listed["items"]]
    assert changed.status_code == 404
    assert run["id"] not in [item["id"] for item in replay["items"]]


def test_co_app_07_runs_list_refuses_an_unknown_state_and_starts_empty(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        bad = client.get(RUNS, params={"state": "in_flight"})
        empty = client.get(RUNS, params={"limit": 1}).json()
    assert bad.status_code == 422
    assert empty == {
        "items": [],
        "counts": dict.fromkeys(
            ("queued", "needs_you", "ready_for_you", "submitted", "failed", "skipped"), 0
        ),
        "next_cursor": None,
    }


def application_of(client: TestClient, job_id: str) -> dict[str, Any] | None:
    items = client.get("/api/v1/applications", params={"limit": 100}).json()["items"]
    found = [item for item in items if item["job"]["id"] == job_id]
    return found[0] if found else None


def i_applied(client: TestClient, run: dict[str, Any]) -> int:
    done = client.patch(
        f"{RUNS}/{run['id']}", json={"state": "submitted"}, headers={"If-Match": '"1"'}
    )
    return done.status_code


async def test_co_trk_01_i_applied_moves_the_tracker_to_applied_but_never_back(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool, marker, "Example Bank", {"new": GOOD, "saved": GOOD, "later": GOOD}
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, company_cap=5)
        runs = {item["job"]["title"].split()[-1]: item for item in prepare(client)["items"]}
        ids = {name: run["job"]["id"] for name, run in runs.items()}
        saved = client.post("/api/v1/applications", json={"job_id": ids["saved"]}).json()
        later = client.post("/api/v1/applications", json={"job_id": ids["later"]}).json()
        moved = client.patch(
            f"/api/v1/applications/{later['id']}",
            json={"stage": "interview"},
            headers={"If-Match": '"1"'},
        )
        assert moved.status_code == 200, moved.text
        assert [i_applied(client, runs[name]) for name in ("new", "saved", "later")] == [200] * 3
        made = application_of(client, ids["new"])
        now_applied = application_of(client, ids["saved"])
        unchanged = application_of(client, ids["later"])
        timeline = client.get(f"/api/v1/applications/{saved['id']}/timeline").json()["items"]
    assert made is not None
    assert made["stage"] == "applied"
    assert made["applied_at"] is not None
    assert now_applied is not None
    assert (now_applied["stage"], now_applied["version"]) == ("applied", saved["version"] + 1)
    moves = [(e["from_stage"], e["to_stage"]) for e in timeline if e["type"] == "stage_changed"]
    assert ("saved", "applied") in moves
    assert unchanged is not None
    assert (unchanged["stage"], unchanged["version"]) == ("interview", 2)


async def test_co_trk_01_another_person_cannot_mark_a_run_applied_in_my_tracker(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as ravi:
        wants(ravi, marker)
        careful(ravi)
        run = prepare(ravi)["items"][0]
        with signed_in_client(fresh_email()) as meera:
            status = i_applied(meera, run)
            meeras = application_of(meera, run["job"]["id"])
        ravis = application_of(ravi, run["job"]["id"])
    assert status == 404
    assert meeras is None
    assert ravis is None

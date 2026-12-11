"""Today: follow-ups due, new strong matches and saved jobs waiting, for one workspace only."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.main import create_app
from careeros_api.platform.crypto import load_kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.platform.worker.queue import Task
from careeros_api.settings import Settings
from careeros_api.today import digest
from careeros_api.today.service import is_contract
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

TODAY = "/api/v1/today"
DIFFERENT = "/api/v1/today/something-different"
EXCELLENT = {"text": "C2C only.", "employment": "Contract", "workplace": "remote"}
# With KNOWN preferences, a job that states everything fits: Excellent under fit-4.
TOP = EXCELLENT | {"title": "Senior Zebra Keeper", "text": "C2C only. $90/hr."}
KNOWN = {
    "work_status": "citizen",
    "work_status_consent": True,
    "rate_floors": [{"tax_term": "c2c", "amount": "80", "currency": "USD", "period": "hour"}],
}


def fresh_email() -> str:
    return f"today-{uuid7().hex[-10:]}@example.com"


async def post_jobs(
    ingest_pool: AsyncConnectionPool, marker: str, jobs: dict[str, tuple[dict[str, str], float]]
) -> None:
    """Public jobs titled "Zebra Keeper <marker> <name>" (or kind["title"] instead of Zebra
    Keeper), each first seen `hours` ago. The marker is also the skill the fit looks for."""
    now = datetime.now(UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company = await repo.ensure_company(conn, f"Zebra Park {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        for name, (kind, hours) in jobs.items():
            job = RawJob(
                source_job_id=f"{marker}-{name}",
                title=f"{kind.get('title', 'Zebra Keeper')} {marker} {name}",
                url=f"https://jobs.example.com/{marker}/{name}",
                text=f"{marker} {kind.get('text', '')}",
                workplace=kind.get("workplace"),
                employment=kind.get("employment"),
            )
            await repo.upsert_postings(
                conn, (board[0], company, f"lever-{marker}"), [job], now - timedelta(hours=hours)
            )


def job_ids(client: TestClient, marker: str) -> dict[str, str]:
    items = client.get("/api/v1/jobs/search", params={"q": marker, "limit": 50}).json()["items"]
    return {item["title"].split()[-1]: item["id"] for item in items}


def track(client: TestClient, admin_db: str, job_id: str, stage: str, age: timedelta) -> str:
    """An application in `stage` with no sign of life for `age`: its whole history is older."""
    app = client.post("/api/v1/applications", json={"job_id": job_id}).json()
    if stage != "saved":
        moved = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": stage},
            headers={"If-Match": f'"{app["version"]}"'},
        )
        assert moved.status_code == 200, moved.text
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE applications SET stage_changed_at = now() - %s WHERE id = %s",
            (age, app["id"]),
        )
        conn.execute(
            "UPDATE application_events SET at = now() - %s WHERE application_id = %s",
            (age, app["id"]),
        )
    application_id: str = app["id"]
    return application_id


def wants_zebra_jobs(client: TestClient, marker: str, **more: Any) -> None:
    """more: other preferences, such as a work status or pay floors."""
    profile = client.post("/api/v1/profiles", json={"name": "Zebra"}).json()
    prefs = more | {
        "titles": [f"{marker} Keeper"],  # both words: other tests also post Zebra Keepers
        "skills": [marker],
        "employment_types": more.get("employment_types", ["contract"]),
        "tax_terms": ["c2c"],
        "workplace": "remote_only",
        "level_floor": "senior",
    }
    saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
    assert saved.status_code == 200, saved.text


def days(n: int, minutes: int = 0) -> timedelta:
    return timedelta(days=n, minutes=minutes)


async def test_co_trk_04_follow_ups_are_due_after_7_days_oldest_first(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    names = ["ten", "seven", "almost", "screen", "vendor", "interview", "closed", "meera"]
    await post_jobs(ingest_pool, marker, {name: ({}, 30) for name in names})
    with signed_in_client("meera@example.com") as meera:
        ids = job_ids(meera, marker)
        meeras = track(meera, admin_db, ids["meera"], "applied", days(10))
    with signed_in_client(fresh_email()) as client:
        apps = {
            "ten": track(client, admin_db, ids["ten"], "applied", days(10)),
            "seven": track(client, admin_db, ids["seven"], "applied", days(7, 1)),
            "almost": track(client, admin_db, ids["almost"], "applied", days(6)),
            "screen": track(client, admin_db, ids["screen"], "screening", days(8)),
            "vendor": track(client, admin_db, ids["vendor"], "submitted_by_vendor", days(9)),
            "interview": track(client, admin_db, ids["interview"], "interview", days(20)),
            "closed": track(client, admin_db, ids["closed"], "applied", days(30)),
        }
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE jobs SET status = 'expired' WHERE id = %s", (ids["closed"],))
        response = client.get(TODAY)
    assert response.status_code == 200, response.text
    body = response.json()
    due = body["follow_ups_due"]
    # Moving into Screening is itself a reply, so the follow-up rule never nudges it.
    assert [item["id"] for item in due] == [apps[n] for n in ("ten", "vendor", "seven")]
    assert meeras not in [item["id"] for item in due]
    assert [item["days_waiting"] for item in due] == [10, 9, 7]
    assert [item["stage"] for item in due] == ["applied", "submitted_by_vendor", "applied"]
    first = due[0]
    assert first["job_id"] == ids["ten"]
    assert first["job_title"] == f"Zebra Keeper {marker} ten"
    assert first["company_name"] == f"Zebra Park {marker}"
    assert f"Zebra Park {marker}" in first["next_step"]
    assert all(item["next_step"] for item in due)
    assert body["counts"]["follow_ups_due"] == 3
    assert body["new_matches"] == []  # no profile yet: no fit, so nothing is called a match
    assert body["saved_not_applied"] == []


async def test_co_trk_04_saved_jobs_wait_after_3_days_oldest_first(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    names = ["five", "three", "almost", "applied", "closed"]
    await post_jobs(ingest_pool, marker, {name: ({}, 30) for name in names})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        apps = {
            "five": track(client, admin_db, ids["five"], "saved", days(5)),
            "three": track(client, admin_db, ids["three"], "saved", days(3, 1)),
            "almost": track(client, admin_db, ids["almost"], "saved", days(3, -60)),
            "applied": track(client, admin_db, ids["applied"], "applied", days(5)),
            "closed": track(client, admin_db, ids["closed"], "saved", days(9)),
        }
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE jobs SET status = 'expired' WHERE id = %s", (ids["closed"],))
        body = client.get(TODAY).json()
    waiting = body["saved_not_applied"]
    assert [item["id"] for item in waiting] == [apps["five"], apps["three"]]
    assert [item["days_waiting"] for item in waiting] == [5, 3]
    assert {item["stage"] for item in waiting} == {"saved"}
    assert all(item["next_step"] for item in waiting)
    assert body["counts"]["saved_not_applied"] == 2
    assert body["follow_ups_due"] == []  # applied 5 days ago is not due yet


async def test_s08_lists_are_capped_and_counts_tell_the_rest(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    names = [f"a{n}" for n in range(8)] + [f"s{n}" for n in range(8)]
    await post_jobs(ingest_pool, marker, {name: ({}, 30) for name in names})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        applied = [track(client, admin_db, ids[f"a{n}"], "applied", days(20 - n)) for n in range(8)]
        saved = [track(client, admin_db, ids[f"s{n}"], "saved", days(20 - n)) for n in range(8)]
        body = client.get(TODAY).json()
    assert [item["id"] for item in body["follow_ups_due"]] == applied[:7]
    assert [item["id"] for item in body["saved_not_applied"]] == saved[:7]
    assert body["counts"]["follow_ups_due"] == 8
    assert body["counts"]["saved_not_applied"] == 8


async def test_co_srch_04_new_strong_matches_of_the_last_day_best_first(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        {
            # Everything known and fitting (level, pay, work status): Excellent under fit-4.
            "best": (TOP, 1),
            "older": (TOP, 20),
            # Title, skills, level, job type and workplace known; tax terms and pay not: good.
            "good": (
                {"title": "Senior Zebra Keeper", "employment": "Contract", "workplace": "remote"},
                2,
            ),
            "fair": ({"title": "Llama Groomer"}, 1),
            "yesterday": (EXCELLENT, 25),
            "saved": (EXCELLENT, 1),
        },
    )
    with psycopg.connect(admin_db, autocommit=True) as conn:
        # A job the other workspace captured: never shown to anyone else.
        conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES ('paste', %s, 'https://x.example', %s, %s, '{}', '\\x00', now(), now(), %s)",
            (marker, f"Zebra Keeper {marker} meera", marker, world.meera.workspace_id),
        )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker, **KNOWN)
        ids = job_ids(client, marker)
        track(client, admin_db, ids["saved"], "saved", days(0))
        mine = client.post(
            "/api/v1/jobs/capture",
            json={
                "url": f"https://careers.example.com/{marker}",
                "posting": {
                    "title": f"Senior Zebra Keeper {marker} mine",
                    "description": marker,
                    "employment_type": "Contract",
                    "location": "Remote",
                },
            },
        )
        assert mine.status_code == 201, mine.text
        body = client.get(TODAY).json()
    matches = body["new_matches"]
    shown = [item["title"].split()[-1] for item in matches]
    assert shown[:2] == ["best", "older"]  # same score: the newer one first
    assert sorted(shown[2:]) == ["good", "mine"]  # good, and the workspace's own capture
    assert [item["fit"]["label"] for item in matches[:2]] == ["excellent", "excellent"]
    assert {item["fit"]["label"] for item in matches[2:]} == {"good"}
    assert matches[0]["id"] == ids["best"]
    assert body["counts"]["new_matches"] == 4


async def test_a_contract_job_comes_before_a_full_time_one_for_someone_who_takes_contracts(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    """Contract-first: with a contract type in the preferences, a confirmed contract job leads
    the strong matches even when a full-time job scores a little higher. Nothing is dropped."""
    marker = f"zq{uuid7().hex[-10:]}"
    ft = {"title": "Senior Zebra Keeper", "employment": "Full-time", "workplace": "remote"}
    await post_jobs(
        ingest_pool,
        marker,
        {"ft": (ft | {"text": "$90/hr"}, 1), "ctr": (ft | {"employment": "Contract"}, 5)},
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker, **KNOWN, employment_types=["full_time", "contract"])
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        body = client.get(TODAY).json()
    score = {item["title"].split()[-1]: item["fit"]["score"] for item in found}
    assert score["ft"] > score["ctr"]
    assert [item["title"].split()[-1] for item in body["new_matches"]] == ["ctr", "ft"]


async def test_full_time_stays_first_when_the_preferences_name_no_contract_type(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    ft = {"title": "Senior Zebra Keeper", "employment": "Full-time", "workplace": "remote"}
    await post_jobs(
        ingest_pool,
        marker,
        {"ft": (ft | {"text": "$90/hr"}, 1), "ctr": (ft | {"employment": "Contract"}, 5)},
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker, **KNOWN, employment_types=["full_time"])
        body = client.get(TODAY).json()
    assert [item["title"].split()[-1] for item in body["new_matches"]][:1] == ["ft"]


async def test_co_fit_02_few_preferences_mean_fewer_strong_matches_under_fit_4(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    """The old sparse setup (no pay floor, no work status): under fit-4 a job with pay, work
    status and level unknown is Good, and one with job type, tax terms and workplace unknown too
    falls to Fair, so it is no longer a strong match. A pay floor and work status bring it back."""
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        {"stated": (EXCELLENT, 1), "sparse": ({"title": "Senior Zebra Keeper"}, 2)},
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        matches = client.get(TODAY).json()["new_matches"]
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    labels = {item["title"].split()[-1]: item["fit"]["label"] for item in found}
    assert labels == {"stated": "good", "sparse": "fair"}
    assert [item["title"].split()[-1] for item in matches] == ["stated"]


async def test_s08_at_most_5_new_matches(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {f"e{n}": (EXCELLENT, n + 1) for n in range(6)})
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        body = client.get(TODAY).json()
    assert [item["title"].split()[-1] for item in body["new_matches"]] == [
        f"e{n}" for n in range(5)
    ]
    assert body["counts"]["new_matches"] == 6


async def test_co_eval_03_today_logs_the_matches_it_shows_with_positions(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {f"e{n}": (EXCELLENT, n + 1) for n in range(6)})
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        user_id = client.get("/api/v1/me").json()["id"]
        shown = [item["id"] for item in client.get(TODAY).json()["new_matches"]]
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT job_id::text, data FROM action_events"
            " WHERE user_id = %s AND type = 'job.impression' AND data->>'list' = 'today'"
            " ORDER BY id",
            (user_id,),
        ).fetchall()
    assert len(shown) == 5  # the sixth match is counted, not shown, so not logged
    assert rows == [(job, {"list": "today", "position": n + 1}) for n, job in enumerate(shown)]


async def test_co_eval_04_one_marked_something_different_job_off_the_strong_list(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        {"best": (TOP, 1), "other": ({"title": "Llama Groomer"}, 1)},
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker, **KNOWN)
        user_id = client.get("/api/v1/me").json()["id"]
        body = client.get(TODAY).json()
        slot = client.get(DIFFERENT).json()
        again = client.get(DIFFERENT).json()
        client.get(DIFFERENT)
    assert slot["job"]["fit"]["label"] not in ("excellent", "good")
    assert slot["job"]["id"] not in [item["id"] for item in body["new_matches"]]
    assert 1 <= slot["position"] <= len(body["new_matches"]) + 1
    assert again == slot  # the same pick all day
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT job_id::text, data FROM action_events WHERE user_id = %s"
            " AND type = 'job.impression' AND data->>'list' = 'today_different'",
            (user_id,),
        ).fetchall()
    # Asked three times, logged once.
    assert row == [(slot["job"]["id"], {"list": "today_different", "position": slot["position"]})]


async def test_co_eval_03_the_daily_digest_logs_no_jobs_as_shown(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    """The digest reads Today in the background: the person saw nothing, so no impressions."""
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {f"e{n}": (EXCELLENT, n + 1) for n in range(3)})
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        me = client.get("/api/v1/me").json()
        at = (datetime.now(UTC) - timedelta(minutes=5)).strftime("%H:%M")
        put = client.put(
            "/api/v1/today/digest/settings", json={"on": True, "time": at, "time_zone": "UTC"}
        )
        assert put.status_code == 200, put.text
    task = Task(
        id=1,
        kind=digest.TASK_KIND,
        key=f"today.digest:{me['id']}",
        workspace_id=UUID(me["workspace_id"]),
        user_id=UUID(me["id"]),
        payload={},
        attempts=1,
        max_attempts=3,
        lease_token=1,
    )
    kek = load_kek(Settings(data_key=DATA_KEY))
    await digest.handlers(app_pool, kek)[digest.TASK_KIND](task)
    with psycopg.connect(admin_db) as conn:
        made = conn.execute(
            "SELECT counts->'counts'->>'new_matches' FROM today_digests WHERE user_id = %s",
            (me["id"],),
        ).fetchone()
        shown = conn.execute(
            "SELECT count(*) FROM action_events WHERE user_id = %s AND type = 'job.impression'",
            (me["id"],),
        ).fetchone()
    assert made == ("3",)  # the digest did see the 3 matches
    assert shown == (0,)


async def test_co_int_01_interviews_of_the_coming_week_soonest_first(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    now = datetime.now(UTC)
    with signed_in_client(fresh_email()) as client:
        app = track(client, admin_db, job_ids(client, marker)["one"], "interview", days(1))
        for when, kind in (
            (days(2), "client_manager"),
            (days(1), "vendor_screen"),
            (days(10), "hr_final"),
            (-days(2), "client_technical"),
        ):
            made = client.post(
                f"/api/v1/applications/{app}/rounds",
                json={
                    "round_type": kind,
                    "starts_at": (now + when).isoformat(),
                    "other_tz": "America/Chicago",
                },
            )
            assert made.status_code == 201, made.text
        body = client.get(TODAY).json()
    kinds = [item["round_type"] for item in body["interviews_soon"]]
    assert kinds == ["vendor_screen", "client_manager"]  # not next week's, not last week's
    assert body["interviews_soon"][0]["job"]["title"].endswith(f"{marker} one")
    assert body["counts"]["interviews_soon"] == 2


def test_g40_an_empty_account_gets_empty_lists(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        response = client.get(TODAY)
    assert response.status_code == 200
    assert response.json() == {
        "follow_ups_due": [],
        "new_matches": [],
        "saved_not_applied": [],
        "interviews_soon": [],
        "debriefs_due": [],
        "reviews_due": [],
        "round_nudges": [],
        "legal_reconfirm": None,
        "counts": {
            "follow_ups_due": 0,
            "new_matches": 0,
            "saved_not_applied": 0,
            "interviews_soon": 0,
            "maybe_ghosted": 0,
            "debriefs_due": 0,
            "reviews_due": 0,
        },
    }


def test_g40_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(TODAY)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_co_trk_04_an_archived_application_is_never_due(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"kept": ({}, 30), "shelved": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        kept = track(client, admin_db, ids["kept"], "applied", days(10))
        shelved = track(client, admin_db, ids["shelved"], "applied", days(10))
        version = client.get(f"/api/v1/applications/{shelved}").json()["version"]
        client.post(
            "/api/v1/applications/bulk",
            json={"action": "archive", "items": [{"id": shelved, "version": version}]},
        )
        body = client.get(TODAY).json()
    assert [item["id"] for item in body["follow_ups_due"]] == [kept]
    assert body["counts"]["follow_ups_due"] == 1


async def test_co_met_01_today_and_follow_ups_use_one_definition_of_due(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"nudged": ({}, 30), "quiet": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        nudged = track(client, admin_db, ids["nudged"], "applied", days(9))
        quiet = track(client, admin_db, ids["quiet"], "applied", days(8))
        sent = client.post(f"/api/v1/applications/{nudged}/events", json={"type": "follow_up_sent"})
        assert sent.status_code == 201, sent.text
        today = client.get(TODAY).json()
        follow_ups = client.get("/api/v1/follow-ups").json()["items"]
    due = [i["application_id"] for i in follow_ups if i["reason"] == "follow_up"]
    assert [item["id"] for item in today["follow_ups_due"]] == due == [quiet]
    assert today["counts"]["follow_ups_due"] == len(due)


async def test_co_int_01_an_archived_applications_interview_is_not_coming_up(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        app = track(client, admin_db, job_ids(client, marker)["one"], "interview", days(1))
        starts = (datetime.now(UTC) + days(1)).isoformat()
        made = client.post(
            f"/api/v1/applications/{app}/rounds",
            json={"round_type": "vendor_screen", "starts_at": starts, "other_tz": "UTC"},
        )
        assert made.status_code == 201, made.text
        before = client.get(TODAY).json()["counts"]["interviews_soon"]
        version = client.get(f"/api/v1/applications/{app}").json()["version"]
        client.post(
            "/api/v1/applications/bulk",
            json={"action": "archive", "items": [{"id": app, "version": version}]},
        )
        body = client.get(TODAY).json()
    assert before == 1
    assert body["interviews_soon"] == []
    assert body["counts"]["interviews_soon"] == 0


async def test_co_trk_01_today_counts_applications_that_look_ghosted(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"silent": ({}, 30), "due": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        silent = track(client, admin_db, ids["silent"], "applied", days(30))
        track(client, admin_db, ids["due"], "applied", days(8))
        body = client.get(TODAY).json()
        follow_ups = client.get("/api/v1/follow-ups").json()["items"]
    ghosted = [i["application_id"] for i in follow_ups if i["reason"] == "maybe_ghosted"]
    assert ghosted == [silent]
    assert body["counts"]["maybe_ghosted"] == len(ghosted)
    assert silent not in [item["id"] for item in body["follow_ups_due"]]


def test_a_w2_only_full_time_job_is_not_counted_as_contract() -> None:
    # Full-time employees are paid on W-2 too, so W-2 alone must not move a job ahead.
    def card(kinds: list[str], terms: list[str]) -> Any:
        return SimpleNamespace(
            employment_type=SimpleNamespace(value=kinds), tax_terms=SimpleNamespace(value=terms)
        )

    assert not is_contract(card(["full_time"], ["w2_only"]))
    assert not is_contract(card([], ["w2"]))
    assert is_contract(card(["contract"], ["w2"]))
    assert is_contract(card([], ["c2c"]))


def test_co_eval_04_the_pick_follows_the_persons_own_day() -> None:
    from datetime import date
    from uuid import uuid7

    from careeros_api.today.service import pick_different

    me = uuid7()
    first = pick_different(20, 3, me, date(2026, 12, 10))
    assert pick_different(20, 3, me, date(2026, 12, 10)) == first
    assert len({pick_different(20, 3, me, date(2026, 12, d)) for d in range(1, 29)}) > 1

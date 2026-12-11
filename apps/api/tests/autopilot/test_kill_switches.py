"""Kill switches (CO-AUTO-16): global, per ATS, per person. A switch only stops; Prepare says why.
An ATS whose last hour had more than 2% CAPTCHAs or 403/429 answers is paused for everyone and
the trip is written once to the activity log. Fictional data only."""

from collections.abc import Iterator
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.autopilot import switches
from careeros_api.platform.db import scoped_tx
from tests.autopilot.test_runs import GOOD, careful, fresh_email, post_jobs, prepare, wants
from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

TEAM = "/api/v1/admin/kill-switches"
MINE = "/api/v1/autopilot/switch"


@pytest.fixture(autouse=True)
def clean(admin_db: str) -> Iterator[None]:
    """The database is shared by every test of the run: leave no switch or attempt behind."""
    yield
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM kill_switches")
        conn.execute("DELETE FROM submit_attempts")


@pytest.fixture
def lina(admin_db: str, world: World) -> Iterator[TestClient]:
    boss = fresh_email()  # not a shared address: another test expects lina to be a student
    with signed_in_client(boss) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE users SET role = 'admin' WHERE email = %s", (boss,))
        yield client


def seed_attempts(admin_db: str, ats: str, sent: int, captcha: int) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for outcome, n in (("sent", sent), ("captcha", captcha)):
            conn.execute(
                "INSERT INTO submit_attempts (ats, outcome)"
                " SELECT %s, %s FROM generate_series(1, %s)",
                (ats, outcome, n),
            )


async def record(
    app_pool: AsyncConnectionPool, client: TestClient, ats: str, outcome: switches.Outcome
) -> bool:
    found = client.get("/api/v1/me").json()
    async with scoped_tx(
        app_pool, user_id=UUID(found["id"]), workspace_id=UUID(found["workspace_id"])
    ) as conn:
        return await switches.record_attempt(conn, ats, outcome)


async def test_co_auto_16_25_captchas_in_1000_tries_pause_that_ats_for_everyone(
    admin_db: str, app_pool: AsyncConnectionPool, lina: TestClient
) -> None:
    seed_attempts(admin_db, "greenhouse", sent=975, captcha=24)
    assert await record(app_pool, lina, "greenhouse", "captcha") is True
    [one] = lina.get(TEAM).json()
    assert (one["scope"], one["key"], one["paused"], one["automatic"]) == (
        "ats",
        "greenhouse",
        True,
        True,
    )
    assert "25 of 1,000 = 2.5%" in one["reason"]
    # Another captcha while paused does not trip a second time.
    assert await record(app_pool, lina, "greenhouse", "http_429") is False


async def test_co_auto_16_exactly_2_percent_and_fewer_than_50_tries_do_not_trip(
    admin_db: str, app_pool: AsyncConnectionPool, lina: TestClient
) -> None:
    seed_attempts(admin_db, "lever", sent=980, captcha=19)
    assert await record(app_pool, lina, "lever", "captcha") is False  # 20 of 1,000 = 2.0%
    assert await record(app_pool, lina, "ashby", "captcha") is False  # 1 try only
    assert lina.get(TEAM).json() == []


async def test_co_auto_16_an_automatic_trip_writes_one_activity_row(
    admin_db: str, app_pool: AsyncConnectionPool, lina: TestClient
) -> None:
    seed_attempts(admin_db, "workable", sent=975, captcha=24)
    await record(app_pool, lina, "workable", "captcha")
    await record(app_pool, lina, "workable", "http_403")
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT data FROM action_events WHERE type = 'autopilot.kill_switch_trip'"
            " AND data->>'key' = 'workable'"
        ).fetchall()
    assert len(rows) == 1
    data = rows[0][0]
    assert (data["scope"], "25 of 1,000 = 2.5%" in data["reason"]) == ("ats", True)


def test_co_auto_16_only_admins_use_the_team_switches(lina: TestClient) -> None:
    body = {"scope": "ats", "key": "ashby", "paused": True, "reason": "testing"}
    with signed_in_client(fresh_email()) as other:
        assert other.get(TEAM).status_code == 404
        assert other.put(TEAM, json=body).status_code == 404
    done = lina.put(TEAM, json=body)
    assert done.status_code == 200, done.text
    assert (done.json()["paused"], done.json()["automatic"]) == (True, False)
    back = lina.put(TEAM, json={**body, "paused": False, "reason": "fixed"})
    assert back.json()["paused"] is False


async def test_co_auto_16_prepare_makes_no_run_while_a_switch_blocks_it(
    ingest_pool: AsyncConnectionPool, lina: TestClient
) -> None:
    from uuid import uuid7

    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})  # a lever board
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        pause = {"scope": "ats", "key": "lever", "paused": True, "reason": "too many CAPTCHAs"}
        lina.put(TEAM, json=pause)
        by_ats = prepare(client)
        lina.put(TEAM, json={**pause, "paused": False})
        lina.put(TEAM, json={**pause, "scope": "global", "key": "global"})
        by_all = prepare(client)
        lina.put(TEAM, json={**pause, "scope": "global", "key": "global", "paused": False})
        assert client.put(MINE, json={"paused": True}).json()["paused"] is True
        by_me = prepare(client)
        client.put(MINE, json={"paused": False})
        open_again = prepare(client)
    assert (
        by_ats["items"],
        "Lever is paused for everyone (too many CAPTCHAs)" in by_ats["message"],
    ) == ([], True)
    assert by_all["stopped"] == "paused"
    assert by_all["message"].startswith("Paused: Submitting is paused for everyone")
    assert (by_me["stopped"], "you paused your autopilot" in by_me["message"]) == ("paused", True)
    assert len(open_again["items"]) == 1


def test_co_auto_16_an_odd_source_name_becomes_a_safe_ats_key() -> None:
    assert switches.ats_key("Greenhouse.io") == "greenhouse-io"
    assert switches.ats_key("") == "other"
    assert len(switches.ats_key("x" * 99)) == 60

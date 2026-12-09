"""Follow-ups due and "maybe ghosted" suggestions, from the days of silence on an application."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import ApplicationStage
from careeros_api.followups import REPLY_EVENT, REPLY_STAGES
from careeros_api.followups.service import due
from careeros_api.followups.service import follow_ups_due as rule_for_today
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

TODAY = date(2027, 3, 20)
WAITS = (7, 21)


def row(stage: str = "applied", quiet_days: int = 7, **changes: Any) -> dict[str, Any]:
    last = datetime(2027, 3, 20, 9, tzinfo=UTC) - timedelta(days=quiet_days)
    return {
        "stage": stage,
        "last_activity_at": last,
        "snoozed_until": None,
        "answered": False,
    } | changes


def test_co_trk_04_a_follow_up_is_due_after_n_quiet_days() -> None:
    assert due(row(quiet_days=7), TODAY, *WAITS) == ("follow_up", date(2027, 3, 20))
    assert due(row(quiet_days=12), TODAY, *WAITS) == ("follow_up", date(2027, 3, 15))
    assert due(row(quiet_days=6), TODAY, *WAITS) is None
    assert due(row(quiet_days=3), TODAY, 3, 21) == ("follow_up", date(2027, 3, 20))


def test_co_trk_04_only_waiting_stages_get_follow_ups() -> None:
    for stage in ("applied", "submitted_by_vendor", "screening"):
        assert due(row(stage), TODAY, *WAITS) is not None
    # Ported from careeros tests/applications/test_workflow.py: the interview stage suppresses it.
    for stage in ("saved", "interview", "offer", "rejected", "withdrawn", "ghosted", "accepted"):
        assert due(row(stage), TODAY, *WAITS) is None


def test_co_trk_04_one_nudge_a_reply_or_a_follow_up_sent_answers_it() -> None:
    assert due(row(quiet_days=15, answered=True), TODAY, *WAITS) is None


def test_co_trk_04_a_snooze_moves_the_day() -> None:
    later = date(2027, 3, 25)
    assert due(row(quiet_days=10, snoozed_until=later), TODAY, *WAITS) is None
    assert due(row(quiet_days=10, snoozed_until=TODAY), TODAY, *WAITS) == ("follow_up", TODAY)


def test_co_trk_01_long_silence_only_suggests_ghosted() -> None:
    assert due(row(quiet_days=21, answered=True), TODAY, *WAITS) == (
        "maybe_ghosted",
        date(2027, 3, 20),
    )
    assert due(row("interview", quiet_days=30), TODAY, *WAITS) == (
        "maybe_ghosted",
        date(2027, 3, 11),
    )
    assert due(row("assessment", quiet_days=20), TODAY, *WAITS) is None
    assert due(row("ghosted", quiet_days=90), TODAY, *WAITS) is None
    assert due(row(quiet_days=40, snoozed_until=date(2027, 3, 22)), TODAY, *WAITS) is None


def applied(client: TestClient, marker: str, n: int = 0) -> str:
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][n]
    app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
    client.patch(
        f"/api/v1/applications/{app['id']}", json={"stage": "applied"}, headers={"If-Match": '"1"'}
    )
    return str(app["id"])


def age(admin_db: str, application_id: str, days: int) -> None:
    """Make the application's whole history `days` older, as if time had passed."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE application_events SET at = at - make_interval(days => %s)"
            " WHERE application_id = %s",
            (days, application_id),
        )
        conn.execute(
            "UPDATE applications SET stage_changed_at = stage_changed_at"
            " - make_interval(days => %s) WHERE id = %s",
            (days, application_id),
        )


def listed(client: TestClient) -> dict[str, str]:
    items = client.get("/api/v1/follow-ups").json()["items"]
    return {i["application_id"]: i["reason"] for i in items}


async def test_co_trk_04_follow_ups_due_then_sent_then_maybe_ghosted(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        quiet, fresh = applied(client, marker, 0), applied(client, marker, 1)
        age(admin_db, quiet, 8)
        first = client.get("/api/v1/follow-ups").json()["items"]
        client.post(f"/api/v1/applications/{quiet}/events", json={"type": "follow_up_sent"})
        after_sent = listed(client)
        age(admin_db, quiet, 21)
        later = listed(client)
        stage = client.get(f"/api/v1/applications/{quiet}").json()["stage"]
    mine = [i for i in first if i["application_id"] in (quiet, fresh)]
    assert [(i["application_id"], i["reason"]) for i in mine] == [(quiet, "follow_up")]
    assert marker in mine[0]["job"]["title"]
    assert mine[0]["stage"] == "applied"
    assert fresh not in after_sent
    assert quiet not in after_sent
    assert later.get(quiet) == "maybe_ghosted"
    assert fresh not in later
    assert stage == "applied"  # only a suggestion: the person moves it with one click


async def test_co_trk_04_the_waits_are_each_persons_own(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        defaults = client.get("/api/v1/follow-ups/settings").json()
        app = applied(client, marker)
        age(admin_db, app, 3)
        before = listed(client)
        put = client.put(
            "/api/v1/follow-ups/settings", json={"follow_up_days": 3, "ghost_days": 14}
        )
        after = listed(client)
        bad = client.put(
            "/api/v1/follow-ups/settings", json={"follow_up_days": 0, "ghost_days": 14}
        )
        client.put("/api/v1/follow-ups/settings", json=defaults)  # other tests expect the defaults
    with signed_in_client("meera@example.com") as meera:
        meeras = meera.get("/api/v1/follow-ups/settings").json()
        meeras_list = listed(meera)
    assert defaults == {"follow_up_days": 7, "ghost_days": 21}
    assert app not in before
    assert put.json() == {"follow_up_days": 3, "ghost_days": 14}
    assert after.get(app) == "follow_up"
    assert bad.status_code == 422
    assert meeras == {"follow_up_days": 7, "ghost_days": 21}  # Ravi's change is his own
    assert app not in meeras_list


async def test_co_trk_04_an_upcoming_round_counts_as_activity(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    soon = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, marker)
        client.post(
            f"/api/v1/applications/{app}/rounds",
            json={"round_type": "vendor_screen", "starts_at": soon, "other_tz": "America/Chicago"},
        )
        age(admin_db, app, 10)
        assert app not in listed(client)


async def test_co_trk_04_the_rule_for_today_takes_the_day_it_is_given(
    ingest_pool: AsyncConnectionPool, world: World, app_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applied(client, marker)
    ravi = world.ravi
    today = datetime.now(UTC).date()
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        now = await rule_for_today(conn, ravi.workspace_id, ravi.user_id, today)
        week = await rule_for_today(
            conn, ravi.workspace_id, ravi.user_id, today + timedelta(days=7)
        )
    assert UUID(app) not in {f.application_id for f in now}
    assert UUID(app) in {f.application_id for f in week}


def test_co_trk_04_reply_stages_are_real_stages() -> None:
    assert set(REPLY_STAGES) <= set(get_args(ApplicationStage))
    assert "%(reply)s" in REPLY_EVENT


async def test_co_trk_04_a_move_into_a_reply_stage_or_a_reply_stops_the_nudge(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        moved, replied = applied(client, marker, 0), applied(client, marker, 1)
        client.patch(
            f"/api/v1/applications/{moved}",
            json={"stage": "screening"},
            headers={"If-Match": '"2"'},
        )
        client.post(f"/api/v1/applications/{replied}/events", json={"type": "reply_received"})
        age(admin_db, moved, 8)
        age(admin_db, replied, 8)
        found = listed(client)
    assert moved not in found  # screening = they answered
    assert replied not in found


async def test_co_trk_04_an_archived_application_gets_no_follow_up(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        quiet = applied(client, marker, 2)
        age(admin_db, quiet, 8)
        due = listed(client)
        version = client.get(f"/api/v1/applications/{quiet}").json()["version"]
        client.post(
            "/api/v1/applications/bulk",
            json={"action": "archive", "items": [{"id": quiet, "version": version}]},
        )
        after = listed(client)
    assert due.get(quiet) == "follow_up"
    assert quiet not in after

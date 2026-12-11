"""The daily digest (careeros-architecture research/notes/strategy/autopilot.md:206): once a day, at
the person's own time, one digest of what waits for a decision; its title says the cost. Shown in
the app only: no email and no push (nothing leaves without the person's click). Fictional people."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.crypto import load_kek
from careeros_api.platform.errors import UnknownTimeZoneError
from careeros_api.platform.worker.queue import Task
from careeros_api.settings import Settings
from careeros_api.today import digest
from careeros_api.today.schemas import DigestSettingsIn, TodayCounts
from tests.conftest import DATA_KEY
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SETTINGS = "/api/v1/today/digest/settings"
LATEST = "/api/v1/today/digest"


def counts(**given: int) -> TodayCounts:
    zero = dict.fromkeys(TodayCounts.model_fields, 0)
    return TodayCounts(**{**zero, **given})


@pytest.mark.parametrize(
    ("decisions", "title"),
    [
        (0, "Nothing to decide today"),
        (1, "1 decision · about 1 min"),
        (4, "4 decisions · about 3 min"),  # the book's own example
        (9, "9 decisions · about 7 min"),
    ],
)
def test_co_auto_digest_title_says_the_cost(decisions: int, title: str) -> None:
    assert digest.title(decisions) == title


def test_co_auto_digest_counts_only_what_waits_for_a_decision() -> None:
    # An interview is news, not a decision; a maybe-ghosted application is only a suggestion.
    got = counts(follow_ups_due=2, new_matches=1, interviews_soon=5, maybe_ghosted=3)
    assert digest.decisions(got, legal_due=True) == 4


def me(client: TestClient) -> tuple[UUID, UUID]:
    body = client.get("/api/v1/me").json()
    return UUID(body["id"]), UUID(body["workspace_id"])


def test_co_auto_digest_is_off_until_the_person_turns_it_on(admin_db: str) -> None:
    with signed_in_client(f"dina.{uuid7().hex[:8]}@example.com") as client:
        assert client.get(SETTINGS).json() == {"on": False, "time": "08:30", "time_zone": None}
        on = client.put(
            SETTINGS, json={"on": True, "time": "07:15", "time_zone": "America/Chicago"}
        )
        bad_zone = client.put(SETTINGS, json={"on": True, "time": "07:15", "time_zone": "CST"})
        bad_time = client.put(SETTINGS, json={"on": True, "time": "25:00", "time_zone": "UTC"})
        assert client.get(LATEST).json() is None
    assert on.status_code == 200, on.text
    assert on.json() == {"on": True, "time": "07:15", "time_zone": "America/Chicago"}
    assert bad_zone.status_code == 422
    assert bad_time.status_code == 422


def due(admin_db: str) -> set[UUID]:
    # The scheduler's own view (careeros_queue): IDs only.
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("SET ROLE careeros_queue")
        rows = conn.execute("SELECT user_id FROM today_digests_due()").fetchall()
    return {row[0] for row in rows}


def far_from_midnight() -> str:
    """A zone where now is at least an hour from midnight, so now ± 30 minutes is the same day.
    UTC and Tokyo are 9 hours apart, so one of them always is."""
    return next(z for z in ("UTC", "Asia/Tokyo") if 1 <= datetime.now(ZoneInfo(z)).hour <= 22)


def settings_for(client: TestClient, minutes_from_now: int, on: bool = True) -> None:
    zone = far_from_midnight()
    at = (datetime.now(ZoneInfo(zone)) + timedelta(minutes=minutes_from_now)).strftime("%H:%M")
    put = client.put(SETTINGS, json={"on": on, "time": at, "time_zone": zone})
    assert put.status_code == 200, put.text


async def test_co_auto_digest_is_made_once_a_day_after_the_persons_time(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> None:
    with (
        signed_in_client(f"early.{uuid7().hex[:8]}@example.com") as early,
        signed_in_client(f"later.{uuid7().hex[:8]}@example.com") as later,
        signed_in_client(f"off.{uuid7().hex[:8]}@example.com") as off,
    ):
        early_id, early_ws = me(early)
        settings_for(early, -5)
        settings_for(later, 30)
        settings_for(off, -5, on=False)
        later_id, _ = me(later)
        off_id, _ = me(off)
        found = due(admin_db)
        assert early_id in found
        assert later_id not in found
        assert off_id not in found

        assert await digest.enqueue_due(queue_pool) >= 1
        task = Task(
            id=1,
            kind=digest.TASK_KIND,
            key=f"today.digest:{early_id}",
            workspace_id=early_ws,
            user_id=early_id,
            payload={},
            attempts=1,
            max_attempts=3,
            lease_token=1,
        )
        handler = digest.handlers(app_pool, load_kek(Settings(data_key=DATA_KEY)))[digest.TASK_KIND]
        await handler(task)
        await handler(task)  # a second run the same day makes nothing new

        made: Any = early.get(LATEST).json()
        assert made["title"] == digest.title(made["decisions"])
        local = datetime.now(ZoneInfo(far_from_midnight())).date()
        assert made["local_date"] == local.isoformat()
        assert early_id not in due(admin_db)  # done for today
    with psycopg.connect(admin_db, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT count(*) FROM today_digests WHERE user_id = %s", (early_id,)
        ).fetchone()
    assert rows == (1,)


async def test_co_auto_digest_one_bad_zone_never_stops_anyone_elses(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    """Postgres raises on a zone name it does not know; that row is skipped, the rest go on."""
    with (
        signed_in_client(f"good.{uuid7().hex[:8]}@example.com") as good,
        signed_in_client(f"bad.{uuid7().hex[:8]}@example.com") as bad,
    ):
        settings_for(good, -5)
        good_id, _ = me(good)
        bad_id, bad_ws = me(bad)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO digest_settings (workspace_id, user_id, enabled, digest_time, time_zone)"
            " VALUES (%s, %s, true, '00:00', 'Mars/Olympus')",
            (bad_ws, bad_id),
        )
    found = due(admin_db)
    assert good_id in found
    assert bad_id not in found
    # The API refuses a zone Postgres does not know, so a saved one is never skipped silently.
    who = Principal(user_id=bad_id, workspace_id=bad_ws, session_hash=b"")
    body = DigestSettingsIn.model_construct(on=True, time="08:00", time_zone="Mars/Olympus")
    with pytest.raises(UnknownTimeZoneError):
        await digest.put_settings(app_pool, who, body)

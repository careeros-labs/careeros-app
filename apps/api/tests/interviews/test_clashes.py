"""Two rounds of one person at overlapping times: saved anyway, each listing the other."""

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.interviews.test_rounds import add, applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio

# Tests that read the upcoming list need days that stay ahead: about 400 days from now. The written
# offsets fix the instant on any date: 10:00-05:00 is 15:00 UTC.
AHEAD = (datetime.now(UTC) + timedelta(days=400)).date()
DAY, NEXT_DAY = AHEAD.isoformat(), (AHEAD + timedelta(days=1)).isoformat()
# 10:00-11:00 at UTC-5 = 15:00-16:00 UTC.
FIRST = {"starts_at": f"{DAY}T10:00:00-05:00", "ends_at": f"{DAY}T11:00:00-05:00"}


def clash_ids(round_out: dict[str, Any]) -> list[str]:
    return [c["id"] for c in round_out["clashes"]]


def read(client: TestClient, round_id: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/api/v1/rounds/{round_id}").json()
    return body


async def test_g1_an_overlapping_round_is_saved_with_the_clash_on_both(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        one, two = applications(client, marker)[:2]
        first = add(client, one["id"], **FIRST)
        # 11:30 in New York (UTC-4) = 15:30 UTC: inside the first round.
        second = add(
            client,
            two["id"],
            round_type="client_technical",
            starts_at=f"{DAY}T11:30:00-04:00",
            ends_at=f"{DAY}T12:30:00-04:00",
        )
        first_now = read(client, first["id"])
        listed = client.get(f"/api/v1/applications/{one['id']}/rounds").json()["items"]
        upcoming = client.get("/api/v1/interviews", params={"limit": 100}).json()["items"]
    assert first["clashes"] == []
    assert clash_ids(second) == [first["id"]]
    clash = second["clashes"][0]
    assert clash["application_id"] == one["id"]
    assert clash["round_type"] == "vendor_screen"
    assert clash["job"]["title"] == one["job"]["title"]
    assert clash_ids(first_now) == [second["id"]]
    assert clash_ids(next(r for r in listed if r["id"] == first["id"])) == [second["id"]]
    assert clash_ids(next(r for r in upcoming if r["id"] == first["id"])) == [second["id"]]


async def test_g1_touching_rounds_do_not_clash_and_a_round_without_end_lasts_an_hour(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        first = add(client, app["id"], starts_at="2028-07-04T10:00:00Z", ends_at=None)
        right_after = add(
            client,
            app["id"],
            round_type="hr_final",
            starts_at="2028-07-04T11:00:00Z",
            ends_at="2028-07-04T11:30:00Z",
        )
        right_before = add(
            client,
            app["id"],
            round_type="client_manager",
            starts_at="2028-07-04T09:00:00Z",
            ends_at="2028-07-04T10:00:00Z",
        )
        inside_the_hour = add(
            client,
            app["id"],
            round_type="client_panel",
            starts_at="2028-07-04T10:59:00Z",
            ends_at="2028-07-04T11:00:00Z",
        )
    assert right_after["clashes"] == []
    assert right_before["clashes"] == []
    assert clash_ids(inside_the_hour) == [first["id"]]


async def test_g1_a_change_can_make_a_clash_and_a_deleted_round_no_longer_clashes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        first = add(client, app["id"], starts_at="2028-08-01T15:00:00Z", ends_at=None)
        later = add(
            client, app["id"], round_type="hr_final", starts_at="2028-08-02T15:00:00Z", ends_at=None
        )
        moved = client.patch(
            f"/api/v1/rounds/{later['id']}",
            json={"starts_at": "2028-08-01T15:30:00Z"},
            headers={"If-Match": "1"},
        )
        client.delete(f"/api/v1/rounds/{first['id']}", headers={"If-Match": "1"})
        after = read(client, later["id"])
    assert later["clashes"] == []
    assert moved.status_code == 200, moved.text  # a clash is a warning, never a refusal
    assert clash_ids(moved.json()) == [first["id"]]
    assert after["clashes"] == []


async def test_h7_rounds_of_another_workspace_never_clash(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    same_time = {"starts_at": "2028-09-05T15:00:00Z", "ends_at": None}
    with signed_in_client("ravi@example.com") as ravi:
        mine = add(ravi, applications(ravi, marker)[0]["id"], **same_time)
    with signed_in_client("meera@example.com") as meera:
        hers = add(meera, applications(meera, marker)[0]["id"], **same_time)
    with signed_in_client("ravi@example.com") as ravi:
        mine_now = read(ravi, mine["id"])
    assert hers["clashes"] == []
    assert mine_now["clashes"] == []


async def test_h7_a_teammates_round_in_the_same_workspace_never_clashes(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    """Rounds are visible to the whole workspace, so only the person's own rounds may clash."""
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = applications(ravi, marker)[0]
        mine = add(ravi, app["id"], starts_at="2028-10-12T15:00:00Z", ends_at=None)
        later = {"starts_at": "2028-10-12T15:30:00Z", "ends_at": None}
        control = add(ravi, app["id"], round_type="other", **later)
    # As the database admin: Meera in Ravi's workspace, with her own application for the same job
    # and a round of hers inside Ravi's round (a round sits under its own person's application).
    with psycopg.connect(admin_db) as conn:
        theirs = conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id)"
            " SELECT workspace_id, %s, job_id FROM applications WHERE id = %s RETURNING id",
            (world.meera.user_id, app["id"]),
        ).fetchone()
        assert theirs is not None
        row = conn.execute(
            "INSERT INTO interview_rounds (workspace_id, user_id, application_id, round_type,"
            " starts_at, other_tz, private_enc) VALUES (%s, %s, %s, 'other',"
            " '2028-10-12T15:15:00Z', 'UTC', '') RETURNING id",
            (world.ravi.workspace_id, world.meera.user_id, theirs[0]),
        ).fetchone()
    assert row is not None
    try:
        with signed_in_client("ravi@example.com") as ravi:
            mine_now = read(ravi, mine["id"])
    finally:
        # The API never makes such rows (Meera inside Ravi's workspace), so other tests that open
        # Ravi's rounds must not meet them.
        with psycopg.connect(admin_db) as conn:
            conn.execute("DELETE FROM interview_rounds WHERE id = %s", (row[0],))
            conn.execute("DELETE FROM applications WHERE id = %s", (theirs[0],))
    assert clash_ids(mine_now) == [control["id"]]  # never Meera's


def too_close_ids(round_out: dict[str, Any]) -> list[str]:
    return [c["id"] for c in round_out["too_close"]]


async def test_g1_rounds_under_30_minutes_apart_are_too_close_not_clashes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        one, two, three = applications(client, marker)
        first = add(
            client,
            one["id"],
            starts_at="2028-07-11T10:00:00-05:00",
            ends_at="2028-07-11T11:00:00-05:00",
        )
        # Starts as the first ends: no overlap, but no time between the calls.
        touching = add(
            client,
            two["id"],
            round_type="client_technical",
            starts_at="2028-07-11T11:00:00-05:00",
            ends_at=None,
        )
        # The touching round has no end, so it lasts until 12:00; 12:30 leaves 30 minutes.
        roomy = add(
            client,
            three["id"],
            round_type="client_manager",
            starts_at="2028-07-11T12:30:00-05:00",
            ends_at=None,
        )
        first_now = read(client, first["id"])
    assert (touching["clashes"], too_close_ids(touching)) == ([], [first["id"]])
    assert too_close_ids(first_now) == [touching["id"]]
    assert (roomy["clashes"], roomy["too_close"]) == ([], [])


async def test_g1_29_minutes_between_rounds_is_too_close(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        one, two = applications(client, marker)[:2]
        first = add(
            client,
            one["id"],
            starts_at=f"{NEXT_DAY}T10:00:00-05:00",
            ends_at=f"{NEXT_DAY}T11:00:00-05:00",
        )
        near = add(client, two["id"], starts_at=f"{NEXT_DAY}T11:29:00-05:00", ends_at=None)
        upcoming = client.get("/api/v1/interviews", params={"limit": 100}).json()["items"]
    assert too_close_ids(near) == [first["id"]]
    assert too_close_ids(next(r for r in upcoming if r["id"] == first["id"])) == [near["id"]]

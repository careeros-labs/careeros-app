"""CO-NTF-03: one feed of what happened and what needs you, from existing records only.
All fictional."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import (
    KNOWN,
    TOP,
    days,
    fresh_email,
    job_ids,
    post_jobs,
    track,
    wants_zebra_jobs,
)

pytestmark = pytest.mark.anyio

FEED = "/api/v1/notifications"


def by_system(admin_db: str, application_id: str) -> None:
    """The stage moves of this application were made by CareerOS (a mail), not by the person: the
    bell tells what happened to you, never what you just did yourself."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE application_events SET actor = 'system'"
            " WHERE application_id = %s AND from_stage IS NOT NULL",
            (application_id,),
        )


def kinds(body: dict[str, Any]) -> list[str]:
    return [item["kind"] for item in body["items"]]


def test_co_ntf_03_an_empty_account_has_an_empty_feed(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        assert client.get(FEED).json() == {"unread": 0, "quiet": False, "items": []}


def test_co_ntf_03_needs_a_sign_in(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(FEED).status_code == 401


async def test_co_ntf_03_status_change_interview_soon_and_follow_up_due(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30), "two": ({}, 30)})
    now = datetime.now(UTC)
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        moved = track(client, admin_db, ids["one"], "interview", days(1))
        by_system(admin_db, moved)
        waiting = track(client, admin_db, ids["two"], "applied", days(9))
        for when in (timedelta(hours=30), days(5)):
            made = client.post(
                f"/api/v1/applications/{moved}/rounds",
                json={
                    "round_type": "vendor_screen",
                    "starts_at": (now + when).isoformat(),
                    "other_tz": "America/Chicago",
                },
            )
            assert made.status_code == 201, made.text
        body = client.get(FEED).json()

    by_kind = {item["kind"]: item for item in body["items"]}
    # Only the round within 48 hours is "soon"; the one in 5 days is not news yet.
    assert kinds(body).count("interview_soon") == 1
    soon = by_kind["interview_soon"]
    assert soon["title"].endswith(f"{marker} one")
    assert soon["href"] == f"/applications?open={moved}"
    assert by_kind["stage_changed"]["text"] == "Moved to Interview"
    assert by_kind["follow_up_due"]["href"] == f"/applications?open={waiting}"
    assert all(item["unread"] for item in body["items"])
    assert body["unread"] == len(body["items"])


async def test_co_ntf_03_support_reply_and_a_run_that_needs_you(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        job_id = job_ids(client, marker)["one"]
        me = client.get("/api/v1/me").json()
        ticket = client.post("/api/v1/support/tickets", json={"question": "Where is my resume?"})
        assert ticket.status_code == 201, ticket.text
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO support_ticket_replies"
                " (ticket_id, workspace_id, user_id, from_team, body)"
                " VALUES (%s, %s, %s, true, 'It is under Me.')",
                (ticket.json()["id"], me["workspace_id"], me["id"]),
            )
            conn.execute(
                "INSERT INTO autopilot_runs (workspace_id, user_id, job_id, state, reason,"
                " prepare_key) VALUES (%s, %s, %s, 'needs_you', 'A question needs you.', %s)",
                (me["workspace_id"], me["id"], job_id, uuid7()),
            )
        body = client.get(FEED).json()

    by_kind = {item["kind"]: item for item in body["items"]}
    assert by_kind["support_reply"]["href"] == "/settings"
    assert by_kind["run_needs_you"]["text"] == "A question needs you."
    assert by_kind["run_needs_you"]["title"].endswith(f"{marker} one")


async def test_co_ntf_03_read_marks_everything_seen_until_something_new(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        app = track(client, admin_db, job_ids(client, marker)["one"], "applied", days(1))
        by_system(admin_db, app)
        assert client.get(FEED).json()["unread"] == 1
        assert client.post(f"{FEED}/read").status_code == 204
        seen = client.get(FEED).json()
        assert seen["unread"] == 0
        assert [item["unread"] for item in seen["items"]] == [False]
        me = client.get("/api/v1/me").json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO application_events"
                " (workspace_id, application_id, actor, from_stage, to_stage, type)"
                " VALUES (%s, %s, 'system', 'applied', 'screening', 'stage_changed')",
                (me["workspace_id"], app),
            )
        after = client.get(FEED).json()
    assert after["unread"] == 1
    assert after["items"][0]["text"] == "Moved to Screening"
    assert after["items"][0]["unread"] is True


async def test_co_ntf_03_old_news_leaves_the_feed(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        track(client, admin_db, job_ids(client, marker)["one"], "screening", days(20))
        # 20 days old: past the feed's 14 days, and a screening is not nudged (one rule).
        assert client.get(FEED).json() == {"unread": 0, "quiet": False, "items": []}


async def test_co_ntf_03_your_own_moves_are_not_news(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        track(client, admin_db, job_ids(client, marker)["one"], "screening", days(1))
        assert client.get(FEED).json() == {"unread": 0, "quiet": False, "items": []}


async def test_co_ntf_03_new_strong_matches_are_one_item(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool, marker, {"best": (TOP, 1), "fair": ({"title": "Llama Groomer"}, 1)}
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker, **KNOWN)
        body = client.get(FEED).json()
    assert kinds(body) == ["new_matches"]
    assert body["items"][0]["text"] == "1 new job fits you"
    assert body["items"][0]["href"] == "/jobs"
    assert body["unread"] == 1


async def test_co_ntf_03_mail_that_needs_you_is_one_item(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = f"nf{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({}, 30), "two": ({}, 30)})
    with signed_in_client(fresh_email()) as client:
        me = client.get("/api/v1/me").json()
        ids = job_ids(client, marker)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            for name in ("one", "two"):
                application = track(client, admin_db, ids[name], "applied", days(1))
                mail_id = conn.execute(
                    "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                    " subject, received_at) VALUES (%s, %s, %s, 'jobs@example.com', 'Hello', now())"
                    " RETURNING id",
                    (me["workspace_id"], me["id"], f"nf-{uuid7().hex}"),
                ).fetchone()
                assert mail_id is not None
                conn.execute(
                    "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, application_id,"
                    " kind, proposed_stage, status)"
                    " VALUES (%s, %s, %s, %s, 'stage', 'rejected', 'proposed')",
                    (me["workspace_id"], me["id"], mail_id[0], application),
                )
        body = client.get(FEED).json()
    assert kinds(body) == ["mail_needs_you"]
    assert body["items"][0]["text"] == "2 emails need a look"
    assert body["items"][0]["href"] == "/inbox"


SETTINGS = "/api/v1/notification-settings"


def test_co_auto_06_quiet_hours_round_trip_and_are_checked(world: World) -> None:
    quiet = {"start": "22:00", "end": "07:30"}
    with signed_in_client(fresh_email()) as client:
        assert client.get(SETTINGS).json() == {"quiet_hours": None}
        assert client.put(SETTINGS, json={"quiet_hours": quiet}).json() == {"quiet_hours": quiet}
        assert client.get(SETTINGS).json() == {"quiet_hours": quiet}
        for bad in ({"start": "25:00", "end": "07:00"}, {"start": "22:00", "end": "22:00"}):
            assert client.put(SETTINGS, json={"quiet_hours": bad}).status_code == 422
        assert client.put(SETTINGS, json={"quiet_hours": None}).json() == {"quiet_hours": None}
        client.cookies.clear()
        assert client.get(SETTINGS).status_code == 401


def test_co_auto_06_nothing_is_new_during_quiet_hours(world: World, admin_db: str) -> None:
    now = datetime.now(UTC)
    around_now = {
        "start": (now - timedelta(hours=1)).strftime("%H:%M"),
        "end": (now + timedelta(hours=1)).strftime("%H:%M"),
    }
    with signed_in_client(fresh_email()) as client:
        me = client.get("/api/v1/me").json()
        ticket = client.post("/api/v1/support/tickets", json={"question": "Where is my resume?"})
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO support_ticket_replies"
                " (ticket_id, workspace_id, user_id, from_team, body)"
                " VALUES (%s, %s, %s, true, 'It is under Me.')",
                (ticket.json()["id"], me["workspace_id"], me["id"]),
            )
        assert client.put(SETTINGS, json={"quiet_hours": around_now}).status_code == 200
        quiet = client.get(FEED).json()
        client.post(f"{FEED}/read")  # opening the bell in quiet hours keeps the news unseen
        client.put(SETTINGS, json={"quiet_hours": None})
        after = client.get(FEED).json()
    assert (quiet["quiet"], quiet["unread"]) == (True, 0)
    assert [item["unread"] for item in quiet["items"]] == [False]
    assert (after["quiet"], after["unread"]) == (False, 1)

"""CO-UX-01 / CO-TRK-06: one list of what CareerOS did on its own (careeros-architecture
product/requirements.md CO-UX-01: "every automatic action ... with time, target and a link to the
proof"). Only automatic actions: what the person did themself is not in it. Fictional people."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

FEED = "/api/v1/activity"
NOW = datetime.now(UTC)


async def test_co_ux_01_the_feed_lists_what_careeros_did_on_its_own_newest_first(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    email = f"feed.{uuid7().hex[:8]}@example.com"
    with signed_in_client(email) as client:
        me = client.get("/api/v1/me").json()
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        applied = client.post("/api/v1/applications", json={"job_id": jobs[0]["id"]})
        assert applied.status_code == 201, applied.text
    app_id = applied.json()["id"]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        mail_id = mail_for(conn, me, app_id)
        for job, state, reason, skipped_from, hours in (
            (jobs[0], "ready_for_you", "Ready: open the link and submit it yourself.", None, 3),
            (jobs[1], "skipped", "Skipped: possible scam (asks for a fee).", None, 2),
            (jobs[2], "skipped", "You skipped it.", "ready_for_you", 4),  # the person's own
        ):
            at = NOW - timedelta(hours=hours)
            conn.execute(
                "INSERT INTO autopilot_runs (workspace_id, user_id, job_id, state, reason,"
                " prepare_key, created_at, updated_at, skipped_from)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    me["workspace_id"],
                    me["id"],
                    job["id"],
                    state,
                    reason,
                    uuid7(),
                    at,
                    at,
                    skipped_from,
                ),
            )
        made = datetime.now(UTC)  # creating the application wrote its first move just now
        for actor, at in (
            ("system", made + timedelta(seconds=1)),
            ("user", NOW - timedelta(hours=5)),
        ):
            conn.execute(
                "INSERT INTO application_events (workspace_id, application_id, at, actor, type,"
                " from_stage, to_stage, data) VALUES (%s, %s, %s, %s, 'stage_changed', 'saved',"
                " 'applied', %s)",
                (
                    me["workspace_id"],
                    app_id,
                    at,
                    actor,
                    Jsonb({"mail_id": str(mail_id)} if actor == "system" else {}),
                ),
            )
    with signed_in_client(email) as client:
        feed = client.get(FEED).json()["items"]
    with signed_in_client(f"other.{uuid7().hex[:8]}@example.com") as other:
        theirs = other.get(FEED).json()["items"]

    assert [item["kind"] for item in feed] == ["stage_moved", "run_skipped", "run_prepared"]
    moved, skipped, prepared = feed
    assert moved["application_id"] == app_id
    assert moved["proof"] == f"/inbox?mail={mail_id}"
    assert "Applied" in moved["text"]
    assert moved["undo"] == "undo_move"  # still the application's last move (undoMailMove's rule)
    assert moved["event_id"]
    assert skipped["undo"] == "cannot_undo"  # a safety skip never comes back
    assert "possible scam" in skipped["text"]
    assert prepared["undo"] == "none"
    assert prepared["proof"] == "/autopilot"
    assert all(item["job_title"] for item in feed)
    assert theirs == []


def mail_for(conn: psycopg.Connection, me: dict[str, str], app_id: str) -> UUID:
    """A kept mail linked to the application, as the mail that moved it would be."""
    row = conn.execute(
        "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
        " received_at, application_id) VALUES (%s, %s, %s, 'jobs@vendor.example', 'Applied',"
        " now(), %s) RETURNING id",
        (me["workspace_id"], me["id"], f"m-{uuid7().hex}", app_id),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


def test_co_ux_01_a_move_whose_mail_is_gone_cannot_be_undone(admin_db: str) -> None:
    """undoMailMove needs the mail, still linked to the application (81's review)."""
    email = f"gone.{uuid7().hex[:8]}@example.com"
    with signed_in_client(email) as client:
        me = client.get("/api/v1/me").json()
        job = client.get("/api/v1/jobs/search").json()["items"][0]
        app_id = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()["id"]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO application_events (workspace_id, application_id, at, actor, type,"
            " from_stage, to_stage, data) VALUES (%s, %s, now() + interval '1 second', 'system',"
            " 'stage_changed', 'saved', 'applied', %s)",
            (me["workspace_id"], app_id, Jsonb({"mail_id": str(uuid7())})),  # no such mail
        )
    with signed_in_client(email) as client:
        (moved,) = client.get(FEED).json()["items"]
    assert (moved["undo"], moved["proof"]) == ("cannot_undo", "/applications")


def test_co_ux_01_a_later_move_ends_the_undo(admin_db: str) -> None:
    email = f"later.{uuid7().hex[:8]}@example.com"
    with signed_in_client(email) as client:
        me = client.get("/api/v1/me").json()
        job = client.get("/api/v1/jobs/search").json()["items"][0]
        app_id = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()["id"]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        made = datetime.now(UTC)
        for actor, seconds, data in (
            ("system", 1, {"mail_id": str(uuid7())}),
            ("user", 2, {}),  # the person moved it again since
        ):
            conn.execute(
                "INSERT INTO application_events (workspace_id, application_id, at, actor, type,"
                " from_stage, to_stage, data) VALUES (%s, %s, %s, %s, 'stage_changed', 'saved',"
                " 'applied', %s)",
                (me["workspace_id"], app_id, made + timedelta(seconds=seconds), actor, Jsonb(data)),
            )
    with signed_in_client(email) as client:
        (moved,) = client.get(FEED).json()["items"]
    assert moved["undo"] == "cannot_undo"

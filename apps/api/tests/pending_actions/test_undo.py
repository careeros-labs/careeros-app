"""Undo for assistant changes (book product/requirements.md CO-UX-07: each change an assistant made
can be undone for at least 24 hours; architecture/api.md §12.6 `GET /assistant/changes`,
`POST /assistant/changes/{id}/undo`, Idem). Undo runs the inverse of what the approval ran, as the
person, and never overwrites a change made since. Jobs and names are fictional."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.followups import repo as followups
from careeros_api.identity import Principal
from careeros_api.main import create_app
from careeros_api.pending_actions import propose
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, as_role
from tests.pending_actions.test_pending_actions import (
    KEK,
    PENDING,
    ask,
    first_job,
    fresh_email,
    key,
    log_types,
    principal,
    saved,
)
from tests.platform.test_shared_workspace import team  # noqa: F401 (a fixture)
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

CHANGES = "/api/v1/assistant/changes"


def approve(client: TestClient, action_id: UUID) -> None:
    approved = client.post(f"{PENDING}/{action_id}/confirm", headers=key())
    assert approved.status_code == 200, approved.text


def age(admin_db: str, action_id: UUID, hours: int) -> None:
    """As if it was approved this many hours ago."""
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE pending_actions SET created_at = now() - make_interval(hours => %s + 1),"
            " expires_at = now(), decided_at = now() - make_interval(hours => %s) WHERE id = %s",
            (hours, hours, action_id),
        )


def new_application(client: TestClient, marker: str, index: int = 0) -> Any:
    jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    made = client.post("/api/v1/applications", json={"job_id": jobs[index]["id"]})
    assert made.is_success, made.text
    return made.json()


async def snoozed_until(pool: AsyncConnectionPool, who: Principal, app_id: str) -> date | None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await followups.activity(conn, who.workspace_id, who.user_id, ["applied"])
    found: date | None = next(r["snoozed_until"] for r in rows if str(r["id"]) == app_id)
    return found


async def test_co_ux_07_undoing_a_save_unsaves_the_job_once(
    admin_db: str, app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        job = first_job(client, marker)
        made = await propose(app_pool, who, ask("save_job", job["id"]))
        approve(client, made.id)
        listed = client.get(CHANGES).json()["items"]
        same = key()
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=same)
        again = client.post(f"{CHANGES}/{made.id}/undo", headers=same)
        other_key = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        after = saved(client)
        listed_after = client.get(CHANGES).json()["items"]
    assert [(i["id"], i["status"], i["can_undo"]) for i in listed] == [
        (str(made.id), "confirmed", True)
    ]
    item = listed[0]
    assert item["summary"] == f"Saved {job['title']} at {job['company']['name']} to your list"
    window = datetime.fromisoformat(item["undo_until"]) - datetime.fromisoformat(item["decided_at"])
    assert window == timedelta(hours=24)
    assert undone.status_code == 200, undone.text
    assert (undone.json()["status"], undone.json()["can_undo"]) == ("undone", False)
    assert (again.status_code, again.json()) == (200, undone.json())
    assert again.headers["Idempotent-Replayed"] == "true"
    assert other_key.status_code == 409
    assert other_key.json()["error"]["code"] == "pending_action_decided"
    assert after == []
    assert [i["status"] for i in listed_after] == ["undone"]
    assert log_types(admin_db, who.user_id) == ["job.save", "pending.confirmed", "pending.undone"]
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT decided_key IS NOT NULL FROM pending_actions WHERE id = %s", (made.id,)
        ).fetchone()
    assert row == (True,)


async def test_co_ux_07_undoing_a_save_of_a_job_already_saved_keeps_it(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        app = new_application(client, marker)
        made = await propose(app_pool, who, ask("save_job", app["job"]["id"]))
        approve(client, made.id)
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        after = saved(client)
    assert undone.status_code == 200, undone.text
    assert [a["id"] for a in after] == [app["id"]]


async def test_co_ux_07_undoing_a_move_puts_the_stage_back(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        app = new_application(client, marker)
        made = await propose(
            app_pool, who, ask("move_stage", app["id"], {"stage": "interview", "version": 1})
        )
        approve(client, made.id)
        moved = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        back = client.get(f"/api/v1/applications/{app['id']}").json()
    assert moved == "interview"
    assert undone.status_code == 200, undone.text
    assert undone.json()["summary"].startswith("Moved ")
    assert back["stage"] == "saved"


async def test_co_ux_07_a_move_made_since_is_never_overwritten(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        app = new_application(client, marker)
        made = await propose(
            app_pool, who, ask("move_stage", app["id"], {"stage": "applied", "version": 1})
        )
        approve(client, made.id)
        mine = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "screening"},
            headers={"If-Match": "2"},
        )
        assert mine.is_success, mine.text
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
        status = client.get(CHANGES).json()["items"][0]["status"]
    assert undone.status_code == 409
    assert undone.json()["error"]["code"] == "conflict"
    assert (stage, status) == ("screening", "confirmed")


async def test_co_ux_07_undoing_a_reminder_brings_back_the_day_before(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    first, later = date.today() + timedelta(days=3), date.today() + timedelta(days=9)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        app = new_application(client, marker)
        moved = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "applied"},
            headers={"If-Match": "1"},
        )
        assert moved.is_success, moved.text
        mine = client.post(
            f"/api/v1/applications/{app['id']}/events",
            json={"type": "follow_up_snoozed", "remind_on": first.isoformat()},
        )
        assert mine.is_success, mine.text
        made = await propose(
            app_pool, who, ask("snooze_follow_up", app["id"], {"remind_on": later.isoformat()})
        )
        approve(client, made.id)
        during = await snoozed_until(app_pool, who, app["id"])
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        after = await snoozed_until(app_pool, who, app["id"])
        timeline = client.get(f"/api/v1/applications/{app['id']}/timeline").json()["items"]
    reminders = {e["remind_on"]: e["undone"] for e in timeline if e["type"] == "follow_up_snoozed"}
    assert reminders == {first.isoformat(): False, later.isoformat(): True}
    assert during == later
    assert undone.status_code == 200, undone.text
    assert after == first


async def test_co_ux_07_after_24_hours_it_can_no_longer_be_undone(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        job = first_job(client, marker)
        made = await propose(app_pool, who, ask("save_job", job["id"]))
        approve(client, made.id)
        age(admin_db, made.id, 25)
        item = client.get(CHANGES).json()["items"][0]
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        after = saved(client)
    assert item["can_undo"] is False
    assert undone.status_code == 409
    assert undone.json()["error"]["code"] == "undo_window_passed"
    assert [a["job"]["id"] for a in after] == [job["id"]]
    assert log_types(admin_db, who.user_id) == ["job.save", "pending.confirmed"]


async def test_co_ux_07_only_approved_changes_of_the_last_7_days_and_only_those_undo(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        waiting, rejected, old = [
            await propose(app_pool, who, ask("save_job", j["id"])) for j in jobs[:3]
        ]
        assert client.post(f"{PENDING}/{rejected.id}/reject").is_success
        approve(client, old.id)
        age(admin_db, old.id, 8 * 24)
        listed = client.get(CHANGES).json()["items"]
        tries = [client.post(f"{CHANGES}/{a.id}/undo", headers=key()) for a in (waiting, rejected)]
    assert listed == []
    assert [t.status_code for t in tries] == [404, 404]


async def test_h7_a_teammate_or_another_person_cannot_see_or_undo(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    team: tuple[str, str],  # noqa: F811
) -> None:
    asha, sam = team
    marker = await seed(ingest_pool)
    with signed_in_client(sam) as client:
        sams = await propose(
            app_pool, principal(client), ask("save_job", first_job(client, marker)["id"])
        )
        approve(client, sams.id)
    for email in (asha, fresh_email()):
        with signed_in_client(email) as client:
            listed = client.get(CHANGES).json()["items"]
            undone = client.post(f"{CHANGES}/{sams.id}/undo", headers=key())
        assert listed == []
        assert undone.status_code == 404
    with signed_in_client(sam) as client:
        assert client.get(CHANGES).json()["items"][0]["status"] == "confirmed"


async def test_co_ux_07_undo_needs_csrf_a_key_and_a_sign_in(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        made = await propose(
            app_pool, principal(client), ask("save_job", first_job(client, marker)["id"])
        )
        approve(client, made.id)
        no_key = client.post(f"{CHANGES}/{made.id}/undo")
        csrf = client.headers.pop("X-CSRF-Token")
        no_csrf = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        client.headers["X-CSRF-Token"] = csrf
        assert client.get(CHANGES).json()["items"][0]["status"] == "confirmed"
    assert no_key.status_code == 400
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert no_csrf.status_code == 403
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as anon:
        assert anon.get(CHANGES).status_code == 401
        assert anon.post(f"{CHANGES}/{made.id}/undo", headers=key()).status_code == 401


async def test_co_adm_01_the_export_holds_what_undo_needs(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        made = await propose(app_pool, who, ask("save_job", first_job(client, marker)["id"]))
        approve(client, made.id)
        app_id = saved(client)[0]["id"]
    data = await build_export(app_pool, KEK, who, datetime.now(UTC))
    exported = json.loads(data)["pending_actions"]
    assert [(p["status"], p["undo_state"]) for p in exported] == [
        ("confirmed", {"application_id": app_id, "created": True})
    ]


async def test_co_ai_07_an_undo_never_moves_an_application_back_into_accepted(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        app = new_application(client, marker)
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE applications SET stage = 'accepted', version = 2 WHERE id = %s",
                (app["id"],),
            )
        made = await propose(
            app_pool, who, ask("move_stage", app["id"], {"stage": "withdrawn", "version": 2})
        )
        approve(client, made.id)
        item = client.get(CHANGES).json()["items"][0]
        undone = client.post(f"{CHANGES}/{made.id}/undo", headers=key())
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
    assert item["can_undo"] is False
    assert undone.status_code == 409
    assert undone.json()["error"]["code"] == "cannot_undo"
    assert stage == "withdrawn"


async def test_co_ux_07_one_key_never_undoes_a_second_change(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        first, second, third = [
            await propose(app_pool, who, ask("save_job", j["id"])) for j in jobs[:3]
        ]
        approve_key = key()
        approved = client.post(f"{PENDING}/{first.id}/confirm", headers=approve_key)
        assert approved.status_code == 200, approved.text
        approve(client, second.id)
        approve(client, third.id)
        same = key()
        undone = client.post(f"{CHANGES}/{first.id}/undo", headers=same)
        replay = client.post(f"{CHANGES}/{first.id}/undo", headers=same)
        reused = client.post(f"{CHANGES}/{second.id}/undo", headers=same)
        confirm_key_again = client.post(f"{CHANGES}/{third.id}/undo", headers=approve_key)
        own_confirm_key = client.post(f"{CHANGES}/{first.id}/undo", headers=approve_key)
        statuses = {i["id"]: i["status"] for i in client.get(CHANGES).json()["items"]}
        still_saved = {a["job"]["id"] for a in saved(client)}
    assert (undone.status_code, replay.status_code) == (200, 200), undone.text
    assert replay.headers["Idempotent-Replayed"] == "true"
    for refused in (reused, confirm_key_again, own_confirm_key):
        assert refused.status_code == 422, refused.text
        assert refused.json()["error"]["code"] == "idempotency_key_reused"
    assert statuses == {
        str(first.id): "undone",
        str(second.id): "confirmed",
        str(third.id): "confirmed",
    }
    assert still_saved == {jobs[1]["id"], jobs[2]["id"]}


async def test_co_ux_07_an_approve_key_used_for_an_undo_is_refused_for_approving(
    app_pool: AsyncConnectionPool, ingest_pool: AsyncConnectionPool
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        who = principal(client)
        jobs = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        done, waiting = [await propose(app_pool, who, ask("save_job", j["id"])) for j in jobs[:2]]
        approve(client, done.id)
        undo_key = key()
        assert client.post(f"{CHANGES}/{done.id}/undo", headers=undo_key).status_code == 200
        approved = client.post(f"{PENDING}/{waiting.id}/confirm", headers=undo_key)
        left = [i["id"] for i in client.get(PENDING).json()["items"]]
    assert approved.status_code == 422
    assert approved.json()["error"]["code"] == "idempotency_key_reused"
    assert left == [str(waiting.id)]

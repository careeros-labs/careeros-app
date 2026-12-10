"""Export all my data, and delete my account after a grace period (book api.md §12 rows
`POST /me/export`, `DELETE /me`; data.md §7 "Deleted account"; security.md §4.1).

People are made fresh for each test (never Ravi), because the deletion really erases them.
"""

import json
import logging
import time
from collections.abc import MutableMapping
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl
from uuid import UUID, uuid7

import anyio
import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.account import tasks
from careeros_api.identity import Principal
from careeros_api.mail import service as mail_service
from careeros_api.platform import crypto
from careeros_api.platform.worker.runner import run_once
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
LEASE = timedelta(seconds=30)
# Every table that holds a person's rows, and the column naming the person or the workspace.
PERSONAL = {
    "users": "id",
    "memberships": "user_id",
    "sessions": "user_id",
    "auth_identities": "user_id",
    "user_keys": "user_id",
    "consents": "user_id",
    "profiles": "user_id",
    "resumes": "user_id",
    "applications": "user_id",
    "interview_rounds": "user_id",
    "saved_searches": "user_id",
    "application_views": "user_id",
    "watches": "user_id",
    "passed_jobs": "user_id",
    "account_exports": "user_id",
    "contacts": "user_id",
    "contact_applications": "user_id",
    "calls": "user_id",
    "call_applications": "user_id",
    "promises": "user_id",
    "referral_asks": "user_id",
    "journal_entries": "user_id",
    "contract_files": "user_id",
    "plans": "user_id",
    "autopilot_settings": "user_id",
    "autopilot_runs": "user_id",
    "action_events": "user_id",
    "support_tickets": "user_id",
    "support_ticket_replies": "user_id",
}
PER_WORKSPACE = {
    "workspaces": "id",
    "profile_facts": "workspace_id",
    "application_events": "workspace_id",
    "jobs": "owner_workspace_id",
}


def fresh_email() -> str:
    return f"lina-{uuid7().hex[-10:]}@example.com"


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def me(client: TestClient) -> tuple[UUID, UUID]:
    found = client.get("/api/v1/me").json()
    return UUID(found["id"]), UUID(found["workspace_id"])


def fill_account(client: TestClient, marker: str) -> dict[str, Any]:
    """A profile with sealed preferences and contact, a resume, an application with a round and a
    note, follow-up waits, a saved search, a captured job, a pass on it, a contact linked to the
    application and a contract with a file."""
    profile = client.post("/api/v1/profiles", json={"name": "Data roles"}).json()
    prefs = {"titles": ["Data Engineer"], "work_status": "green_card", "work_status_consent": True}
    put = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json=prefs)
    assert put.status_code == 200, put.text
    contact = {"first_name": "Lina", "city": "Austin"}
    assert client.put(f"/api/v1/profiles/{profile['id']}/contact", json=contact).status_code == 200
    resume = client.post(
        "/api/v1/resumes",
        files={"file": ("lina.pdf", pdf_with_lines("Lina Example", "Spark and Kafka"), "x")},
    )
    assert resume.status_code == 201, resume.text
    job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    application = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
    round_in = {
        "round_type": "vendor_screen",
        "starts_at": "2027-03-16T10:00:00-05:00",
        "other_tz": "America/Chicago",
        "notes": "Ask about the end client.",
    }
    made = client.post(f"/api/v1/applications/{application['id']}/rounds", json=round_in)
    assert made.status_code == 201, made.text
    note = {"type": "note", "note": "Lina will call on Friday."}
    added = client.post(f"/api/v1/applications/{application['id']}/events", json=note)
    assert added.status_code == 201, added.text
    version = client.get(f"/api/v1/applications/{application['id']}").json()["version"]
    shelved = client.post(
        "/api/v1/applications/bulk",
        json={"action": "archive", "items": [{"id": application["id"], "version": version}]},
    )
    assert shelved.json()["results"][0]["outcome"] == "changed", shelved.text
    view = {"name": "Archived", "settings": {"archived": True}}
    assert client.post("/api/v1/applications/views", json=view).status_code == 201
    waits = {"follow_up_days": 5, "ghost_days": 30}
    assert client.put("/api/v1/follow-ups/settings", json=waits).status_code == 200
    rules = {"mode": "careful", "daily_cap": 3}
    assert client.put("/api/v1/autopilot/settings", json=rules).status_code == 200
    search = {"name": "Remote data", "filters": {"q": "data"}, "notify": True}
    assert client.post("/api/v1/saved-searches", json=search).status_code == 201
    watch = {"kind": "company", "value": "Example Bank"}
    assert client.post("/api/v1/watches", json=watch).status_code == 201
    captured = client.post(
        "/api/v1/jobs/capture",
        json={"url": f"https://careers.example.com/{marker}", "posting": {"title": "Captured"}},
    )
    assert captured.status_code == 201, captured.text
    person = {"name": "Priya Raman", "role": "vendor_rep", "application_ids": [application["id"]]}
    made = client.post("/api/v1/contacts", json=person)
    assert made.status_code == 201, made.text
    call = {
        "called_at": "2026-12-08T10:00:00Z",
        "told_rate": "$70/hr C2C",
        "application_ids": [application["id"]],
        "promises": [{"who_owes": "them", "text": "Send the RTR"}],
    }
    logged = client.post(f"/api/v1/contacts/{made.json()['id']}/calls", json=call)
    assert logged.status_code == 201, logged.text
    ask = {"application_id": application["id"], "asked_on": "2026-12-01", "note": "On LinkedIn"}
    referral = client.post(f"/api/v1/contacts/{made.json()['id']}/referrals", json=ask)
    assert referral.status_code == 201, referral.text
    entry = client.post("/api/v1/journal", json={"text": "Hard week, but I learned a lot."})
    assert entry.status_code == 201, entry.text
    plan = {
        "applications_target": 10,
        "messages_target": 5,
        "tasks": [{"text": "Call Lina", "done": False}],
    }
    assert client.put("/api/v1/plan", json=plan).status_code == 200
    passed = client.post(
        f"/api/v1/jobs/{captured.json()['id']}/pass", json={"reason": "other", "note": "Too far"}
    )
    assert passed.status_code == 204, passed.text
    ticket = client.post("/api/v1/support/tickets", json={"question": "Where is my export?"})
    assert ticket.status_code == 201, ticket.text
    asked = {"body": "It came, thank you."}
    assert client.post(f"/api/v1/support/tickets/{ticket.json()['id']}/replies", json=asked)
    offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
    deal = client.post(
        f"/api/v1/offers/{offer['id']}/accept", json={}, headers={"Idempotency-Key": str(uuid7())}
    )
    assert deal.status_code == 201, deal.text
    attached = client.post(
        f"/api/v1/contracts/{deal.json()['id']}/files",
        files={"file": ("work-order.pdf", pdf_with_lines("Work order"), "x")},
        data={"kind": "work_order", "label": "WO 7"},
    )
    assert attached.status_code == 201, attached.text
    return {"profile": profile, "application": application}


def fake_google(status: int | None = 200, slow: float = 0) -> tuple[httpx2.AsyncClient, list[str]]:
    """Google's revoke endpoint and the tokens it was asked to forget; None = it never answers,
    slow = seconds it hangs first."""
    revoked: list[str] = []

    async def handle(request: httpx2.Request) -> httpx2.Response:
        revoked.append(dict(parse_qsl(request.content.decode()))["token"])
        await anyio.sleep(slow)
        if status is None:
            raise httpx2.ReadTimeout("no answer", request=request)
        return httpx2.Response(status)

    return httpx2.AsyncClient(transport=httpx2.MockTransport(handle)), revoked


async def work_all(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    google: httpx2.AsyncClient | None = None,
) -> None:
    """What the scheduler and the worker do: queue due account work, then run all of it."""
    await tasks.enqueue_due(queue_pool)
    handlers = tasks.handlers(app_pool, KEK, google or fake_google()[0])
    while await run_once(queue_pool, handlers, "test-worker", LEASE):
        pass


def counts(admin_db: str, user_id: UUID, workspace_id: UUID) -> dict[str, int]:
    found = {}
    with psycopg.connect(admin_db) as conn:
        for tables, value in ((PERSONAL, user_id), (PER_WORKSPACE, workspace_id)):
            for table, column in tables.items():
                row = conn.execute(
                    sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(
                        sql.Identifier(table), sql.Identifier(column)
                    ),
                    (value,),
                ).fetchone()
                assert row is not None
                found[table] = row[0]
    return found


async def test_co_adm_01_export_holds_everything_the_person_owns_opened(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    marker = await seed(ingest_pool)
    email = fresh_email()
    with signed_in_client(email) as client:
        filled = fill_account(client, marker)
        asked = client.post("/api/v1/me/export")
        assert asked.status_code == 202, asked.text
        export = asked.json()
        assert export["status"] == "preparing"
        await work_all(app_pool, queue_pool)
        ready = client.get(f"/api/v1/me/exports/{export['id']}").json()
        file = client.get(f"/api/v1/me/exports/{export['id']}/file")
    assert ready["status"] == "ready"
    assert ready["expires_at"] is not None
    assert file.status_code == 200, file.text
    assert file.headers["cache-control"] == "no-store"
    assert file.headers["content-disposition"].startswith("attachment;")
    data = json.loads(file.content)
    assert data["account"]["email"] == email
    profile = data["profiles"][0]
    assert profile["preferences"]["work_status"] == "green_card"
    assert profile["contact"]["first_name"] == "Lina"
    assert "Spark and Kafka" in [line["text"] for line in data["resumes"][0]["lines"]]
    application = data["applications"][0]
    assert application["id"] == filled["application"]["id"]
    assert application["archived_at"] is not None  # archived ones are the person's data too
    assert data["application_views"][0]["name"] == "Archived"
    assert application["interview_rounds"][0]["notes"] == "Ask about the end client."
    notes = [e for e in application["timeline"] if e["type"] == "note"]
    assert [e["note"] for e in notes] == ["Lina will call on Friday."]
    assert data["follow_up_settings"] == {"follow_up_days": 5, "ghost_days": 30}
    assert data["autopilot"]["settings"]["daily_cap"] == 3
    assert data["autopilot"]["runs"] == []
    assert data["saved_searches"][0]["notify"] is True
    assert [(w["kind"], w["value"]) for w in data["watches"]] == [("company", "Example Bank")]
    assert {c["purpose"] for c in data["consents"]} >= {"terms", "privacy", "age_18_or_older"}
    assert [job["title"] for job in data["captured_jobs"]] == ["Captured"]
    assert [c["name"] for c in data["contacts"]] == ["Priya Raman"]
    assert data["contacts"][0]["applications"][0]["application_id"] == application["id"]
    assert [c["told_rate"] for c in data["calls"]] == ["$70/hr C2C"]
    assert data["calls"][0]["promises"][0]["text"] == "Send the RTR"
    assert [r["note"] for r in data["referrals"]] == ["On LinkedIn"]
    assert [entry["text"] for entry in data["journal"]] == ["Hard week, but I learned a lot."]
    assert data["plan"]["applications_target"] == 10
    assert [t["text"] for t in data["plan"]["day_tasks"]] == ["Call Lina"]
    assert [(p["reason"], p["note"]) for p in data["passed_jobs"]] == [("other", "Too far")]
    assert data["tailoring"] == {"runs": [], "documents": [], "pins": []}
    # Contract files go out as what they are (kind, label, name, size), not their bytes, as resumes.
    [file] = data["money"]["contracts"][0]["files"]
    assert (file["kind"], file["label"], file["name"]) == ("work_order", "WO 7", "work-order.pdf")
    assert set(file) == {
        "id",
        "contract_id",
        "kind",
        "label",
        "name",
        "size_bytes",
        "content_type",
        "created_at",
    }


async def test_co_adm_01_nobody_else_can_see_or_download_an_export(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client(fresh_email()) as owner:
        export = owner.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        assert owner.get(f"/api/v1/me/exports/{export['id']}/file").status_code == 200
    with signed_in_client("meera@example.com") as meera:
        seen = meera.get(f"/api/v1/me/exports/{export['id']}")
        fetched = meera.get(f"/api/v1/me/exports/{export['id']}/file")
    assert (seen.status_code, fetched.status_code) == (404, 404)
    assert fetched.json()["error"]["code"] == "not_found"


async def test_co_adm_01_an_export_link_ends_after_24_hours(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        export = client.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        ready = client.get(f"/api/v1/me/exports/{export['id']}").json()
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE account_exports SET expires_at = now() - interval '1 second' WHERE id = %s",
                (export["id"],),
            )
        await work_all(app_pool, queue_pool)  # the scheduler's step wipes expired files
        late = client.get(f"/api/v1/me/exports/{export['id']}/file")
        status = client.get(f"/api/v1/me/exports/{export['id']}").json()["status"]
    lifetime = _at(ready["expires_at"]) - _at(ready["ready_at"])
    assert timedelta(hours=23, minutes=59) < lifetime <= timedelta(hours=24)
    assert late.status_code == 404
    assert status == "expired"
    with psycopg.connect(admin_db) as conn:
        stored = conn.execute(
            "SELECT body_enc FROM account_exports WHERE id = %s", (export["id"],)
        ).fetchone()
    assert stored == (None,)  # no sealed copy of the person's data is left behind


def test_co_adm_01_only_the_queue_role_may_list_everyones_account_work(world: World) -> None:
    """The due list holds every person's IDs, so the API's role may not read it."""
    for call in ("SELECT * FROM account_work_due('1 day')", "SELECT account_exports_expire()"):
        with (
            psycopg.connect(as_role("careeros_app")) as conn,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            conn.execute(call)
        with psycopg.connect(as_role("careeros_queue")) as conn:
            conn.execute(call)


def test_co_adm_01_export_requests_are_rate_limited(world: World) -> None:
    with signed_in_client(fresh_email(), limit_account_export_per_user=1) as client:
        first = client.post("/api/v1/me/export")
        second = client.post("/api/v1/me/export")
    assert first.status_code == 202
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"
    assert int(second.headers["retry-after"]) > 0


def test_co_adm_01_export_and_delete_need_a_recent_sign_in(admin_db: str, world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE sessions SET reauth_at = now() - interval '11 minutes' WHERE user_id = %s",
                (user_id,),
            )
        export = client.post("/api/v1/me/export")
        deletion = client.delete("/api/v1/me")
        still = client.get("/api/v1/me/deletion")
    assert (export.status_code, deletion.status_code) == (403, 403)
    assert export.json()["error"]["code"] == "reauth_required"
    assert deletion.json()["error"]["code"] == "reauth_required"
    assert still.json() is None


def add_extension_grant(admin_db: str, user_id: UUID, workspace_id: UUID) -> UUID:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "INSERT INTO oauth_grants (workspace_id, user_id, client_id, scopes)"
            " VALUES (%s, %s, 'careeros-extension', '{jobs:save}') RETURNING id",
            (workspace_id, user_id),
        ).fetchone()
    assert row is not None
    grant_id: UUID = row[0]
    return grant_id


def grant_revoked(admin_db: str, grant_id: UUID) -> bool:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT revoked_at IS NOT NULL FROM oauth_grants WHERE id = %s", (grant_id,)
        ).fetchone()
    assert row is not None
    return bool(row[0])


def test_co_adm_01_asking_to_delete_ends_extension_sign_ins_at_once(
    admin_db: str, world: World
) -> None:
    """Book security.md 4.1: connected apps lose access on the request; the web sign-in stays so
    the person can still cancel."""
    with signed_in_client(fresh_email()) as other:
        others = add_extension_grant(admin_db, *me(other))
    with signed_in_client(fresh_email()) as client:
        mine = add_extension_grant(admin_db, *me(client))
        assert client.delete("/api/v1/me").status_code == 202
        still_signed_in = client.get("/api/v1/me/deletion")
    assert grant_revoked(admin_db, mine)
    assert not grant_revoked(admin_db, others)
    assert still_signed_in.status_code == 200
    assert still_signed_in.json() is not None


async def test_co_adm_01_delete_waits_30_days_and_can_be_cancelled(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
        asked = client.delete("/api/v1/me")
        again = client.delete("/api/v1/me")
        shown = client.get("/api/v1/me/deletion").json()
        with signed_in_client("meera@example.com") as meera:
            others = meera.get("/api/v1/me/deletion").json()
            not_hers = meera.delete("/api/v1/me/deletion")
        await work_all(app_pool, queue_pool)  # not due yet: nothing happens
        alive = client.get("/api/v1/me").status_code
        cancelled = client.delete("/api/v1/me/deletion")
        after_cancel = client.get("/api/v1/me/deletion").json()
        twice = client.delete("/api/v1/me/deletion")
    assert asked.status_code == 202, asked.text
    assert again.status_code == 202
    assert again.json() == asked.json()  # a double click is one request
    wait = _at(shown["due_at"]) - _at(shown["requested_at"])
    assert wait == timedelta(days=30)
    assert others is None
    assert not_hers.status_code == 404
    assert alive == 200
    assert cancelled.status_code == 204
    assert after_cancel is None
    assert twice.status_code == 404
    # A cancelled request never runs, even once its date has passed.
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE account_deletions SET due_at = now() - interval '1 second' WHERE user_id = %s",
            (user_id,),
        )
    await work_all(app_pool, queue_pool)
    assert counts(admin_db, user_id, workspace_id)["users"] == 1


async def test_co_adm_01_after_the_grace_every_row_goes_and_the_key_is_shredded(
    admin_db: str,
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    marker = await seed(ingest_pool)
    email = fresh_email()
    with signed_in_client(email) as client:
        user_id, workspace_id = me(client)
        fill_account(client, marker)
        client.post("/api/v1/me/export")
        assert client.delete("/api/v1/me").status_code == 202
        # Someone else with the same kinds of data, and a deletion of their own not due yet.
        with signed_in_client(fresh_email()) as other:
            other_ids = me(other)
            fill_account(other, marker)
            assert other.delete("/api/v1/me").status_code == 202
        before = counts(admin_db, user_id, workspace_id)
        other_before = counts(admin_db, *other_ids)
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE account_deletions SET due_at = now() - interval '1 second'"
                " WHERE user_id = %s",
                (user_id,),
            )
        await work_all(app_pool, queue_pool)
        signed_out = client.get("/api/v1/me")
    kinds = (
        "user_keys",
        "resumes",
        "interview_rounds",
        "jobs",
        "autopilot_settings",
        "promises",
        "journal_entries",
        "contract_files",
        "plans",
        "passed_jobs",
        "action_events",
    )
    assert all(before[table] > 0 for table in kinds)
    assert counts(admin_db, user_id, workspace_id) == {
        table: 0 for table in PERSONAL | PER_WORKSPACE
    }
    assert counts(admin_db, *other_ids) == other_before
    assert signed_out.status_code == 401
    with psycopg.connect(admin_db) as conn:
        links = conn.execute("SELECT count(*) FROM magic_link_tokens WHERE email = %s", (email,))
        assert links.fetchone() == (0,)
        # What stays is a tombstone with IDs and times only, so a restore can be replayed.
        kept = conn.execute(
            "SELECT workspace_id, done_at IS NOT NULL FROM account_deletions WHERE user_id = %s",
            (user_id,),
        ).fetchall()
    assert kept == [(workspace_id, True)]


async def due_deletion(admin_db: str, app_pool: AsyncConnectionPool, token: str | None) -> UUID:
    """A fresh person whose deletion is due now, with a connected Gmail when token is given."""
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
        assert client.delete("/api/v1/me").status_code == 202
    if token is not None:
        who = Principal(user_id=user_id, workspace_id=workspace_id, session_hash=b"")
        await mail_service.save(app_pool, KEK, who, "lina@example.com", ["gmail.readonly"], token)
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE account_deletions SET due_at = now() - interval '1 second' WHERE user_id = %s",
            (user_id,),
        )
    return user_id


def rows_left(admin_db: str, user_id: UUID) -> tuple[int, int]:
    with psycopg.connect(admin_db) as conn:
        users = conn.execute("SELECT count(*) FROM users WHERE id = %s", (user_id,)).fetchone()
        mail = conn.execute(
            "SELECT count(*) FROM mail_accounts WHERE user_id = %s", (user_id,)
        ).fetchone()
    assert users is not None
    assert mail is not None
    return users[0], mail[0]


async def test_co_mail_01_account_erase_revokes_the_gmail_grant(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    user_id = await due_deletion(admin_db, app_pool, "fake-refresh-lina-1")
    google, revoked = fake_google()
    await work_all(app_pool, queue_pool, google)
    assert revoked == ["fake-refresh-lina-1"]
    assert rows_left(admin_db, user_id) == (0, 0)


@pytest.mark.parametrize("status", [500, None], ids=["google-500", "google-timeout"])
async def test_co_mail_01_account_erase_goes_on_when_google_revoke_fails(
    status: int | None,
    admin_db: str,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    caplog: Any,
) -> None:
    caplog.set_level(logging.DEBUG)
    user_id = await due_deletion(admin_db, app_pool, "fake-refresh-lina-2")
    google, revoked = fake_google(status)
    await work_all(app_pool, queue_pool, google)
    assert revoked == ["fake-refresh-lina-2"]
    assert rows_left(admin_db, user_id) == (0, 0)
    warned = [r for r in caplog.records if r.getMessage() == "mail.revoke_failed"]
    assert [(r.levelname, r.__dict__["user_id"]) for r in warned] == [("WARNING", str(user_id))]
    assert "fake-refresh-lina-2" not in caplog.text


async def test_co_mail_01_account_erase_without_a_mailbox_calls_no_google(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    user_id = await due_deletion(admin_db, app_pool, None)
    google, revoked = fake_google()
    await work_all(app_pool, queue_pool, google)
    assert revoked == []
    assert rows_left(admin_db, user_id) == (0, 0)


async def ask_to_delete_with_mailbox(
    app_pool: AsyncConnectionPool, google: httpx2.AsyncClient, token: str
) -> tuple[UUID, int]:
    """A fresh person with a connected Gmail asks to delete; their id and the answer's status."""
    with signed_in_client(fresh_email(), google_http=google) as client:
        user_id, workspace_id = me(client)
        who = Principal(user_id=user_id, workspace_id=workspace_id, session_hash=b"")
        await mail_service.save(app_pool, KEK, who, "lina@example.com", ["gmail.readonly"], token)
        asked = client.delete("/api/v1/me")
    return user_id, asked.status_code


def make_due(admin_db: str, user_id: UUID) -> None:
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE account_deletions SET due_at = now() - interval '1 second' WHERE user_id = %s",
            (user_id,),
        )


async def test_co_mail_01_asking_to_delete_revokes_the_gmail_grant_at_once(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    google, revoked = fake_google()
    user_id, status = await ask_to_delete_with_mailbox(app_pool, google, "fake-refresh-lina-3")
    assert status == 202
    assert revoked == ["fake-refresh-lina-3"]
    assert rows_left(admin_db, user_id) == (1, 1)
    make_due(admin_db, user_id)
    await work_all(app_pool, queue_pool, google)
    assert revoked == ["fake-refresh-lina-3", "fake-refresh-lina-3"]
    assert rows_left(admin_db, user_id) == (0, 0)


@pytest.mark.parametrize("status", [500, None], ids=["google-500", "google-timeout"])
async def test_co_mail_01_asking_to_delete_answers_202_when_google_revoke_fails(
    status: int | None, app_pool: AsyncConnectionPool, world: World, caplog: Any
) -> None:
    caplog.set_level(logging.DEBUG)
    google, revoked = fake_google(status)
    user_id, answered = await ask_to_delete_with_mailbox(app_pool, google, "fake-refresh-lina-4")
    assert answered == 202
    assert revoked == ["fake-refresh-lina-4"]
    warned = [r for r in caplog.records if r.getMessage() == "mail.revoke_failed"]
    assert [(r.levelname, r.__dict__["user_id"]) for r in warned] == [("WARNING", str(user_id))]
    assert "fake-refresh-lina-4" not in caplog.text


async def test_co_mail_01_account_erase_skips_google_when_the_token_no_longer_opens(
    admin_db: str, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, world: World
) -> None:
    user_id = await due_deletion(admin_db, app_pool, "fake-refresh-lina-5")
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE mail_accounts SET token_enc = %s WHERE user_id = %s", (b"\0" * 40, user_id)
        )
    google, revoked = fake_google()
    await work_all(app_pool, queue_pool, google)
    assert revoked == []
    assert rows_left(admin_db, user_id) == (0, 0)


async def test_co_mail_01_a_hanging_google_revoke_is_given_up_after_the_wait(
    app_pool: AsyncConnectionPool, world: World, caplog: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mail_service, "REVOKE_WAIT", 0.2)
    caplog.set_level(logging.DEBUG)
    # Google hangs 10 s; giving up after the 0.2 s wait keeps the whole request (sign-in
    # included) well under 5 s, with room for a busy machine. Wall clock: this times a real wait.
    google, revoked = fake_google(slow=10)
    started = time.monotonic()
    user_id, answered = await ask_to_delete_with_mailbox(app_pool, google, "fake-refresh-lina-6")
    assert time.monotonic() - started < 5
    assert answered == 202
    assert revoked == ["fake-refresh-lina-6"]
    warned = [r for r in caplog.records if r.getMessage() == "mail.revoke_failed"]
    assert [r.__dict__["user_id"] for r in warned] == [str(user_id)]
    assert "fake-refresh-lina-6" not in caplog.text


def timed_delete(client: TestClient) -> tuple[int, float, float]:
    """DELETE /api/v1/me through the bare app (the test client waits for background work before
    it returns): the status, seconds until the answer was fully sent, seconds until all was done."""
    cookie = "; ".join(f"{name}={value}" for name, value in client.cookies.items())
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "DELETE",
        "scheme": "https",
        "path": "/api/v1/me",
        "raw_path": b"/api/v1/me",
        "root_path": "",
        "query_string": b"",
        "server": ("testserver", 443),
        "client": ("127.0.0.1", 50000),
        "headers": [
            (b"host", b"testserver"),
            (b"cookie", cookie.encode()),
            (b"x-csrf-token", client.headers["X-CSRF-Token"].encode()),
        ],
    }
    seen: dict[str, Any] = {}

    async def run_app() -> float:
        answered = anyio.Event()
        asked = False

        async def receive() -> dict[str, Any]:
            nonlocal asked
            if not asked:
                asked = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await answered.wait()
            return {"type": "http.disconnect"}

        async def send(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
            elif not message.get("more_body", False):
                seen["answered_at"] = time.monotonic()
                answered.set()

        started = time.monotonic()
        await client.app(scope, receive, send)
        return started

    assert client.portal is not None
    started = client.portal.call(run_app)
    return seen["status"], seen["answered_at"] - started, time.monotonic() - started


async def test_co_mail_01_asking_to_delete_answers_before_google_does(
    app_pool: AsyncConnectionPool, world: World, caplog: Any
) -> None:
    caplog.set_level(logging.DEBUG)
    google, revoked = fake_google(slow=3)
    with signed_in_client(fresh_email(), google_http=google) as client:
        user_id, workspace_id = me(client)
        who = Principal(user_id=user_id, workspace_id=workspace_id, session_hash=b"")
        await mail_service.save(
            app_pool, KEK, who, "lina@example.com", ["gmail.readonly"], "fake-refresh-lina-7"
        )
        status, answered_after, done_after = timed_delete(client)
    assert status == 202
    assert answered_after < 1
    assert done_after >= 3
    assert revoked == ["fake-refresh-lina-7"]
    assert "mail.revoke_failed" not in caplog.text

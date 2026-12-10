"""Saving a job can be undone while it is only saved; a job with real history stays. Fictional
people only."""

import inspect
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo
from careeros_api.platform.db import scoped_tx
from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio


def save(client: TestClient, job: str) -> dict[str, Any]:
    saved: dict[str, Any] = client.post("/api/v1/applications", json={"job_id": job}).json()
    return saved


def unsave(client: TestClient, app: dict[str, Any]) -> Any:
    return client.delete(f"/api/v1/applications/{app['id']}")


async def test_co_ai_07_a_saved_job_can_be_unsaved_and_saved_again(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        job = job_ids(client, marker)[0]
        first = save(client, job)
        gone = unsave(client, first)
        mine = client.get(f"/api/v1/jobs/{job}").json()["my_application"]
        listed = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
        again = client.post("/api/v1/applications", json={"job_id": job})
    assert gone.status_code == 204, gone.text
    assert mine is None
    assert first["id"] not in listed
    assert again.status_code == 201


async def test_co_trk_01_a_job_with_history_stays_with_a_plain_reason(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        applied, noted = (save(client, job) for job in job_ids(client, marker)[:2])
        move(client, applied, "applied")
        client.post(
            f"/api/v1/applications/{noted['id']}/events", json={"type": "note", "note": "x"}
        )
        refused = [unsave(client, applied), unsave(client, noted)]
        still = [a["id"] for a in client.get("/api/v1/applications").json()["items"]]
    for answer in refused:
        assert (answer.status_code, answer.json()["error"]["code"]) == (
            409,
            "application_has_history",
        )
    assert {applied["id"], noted["id"]} <= set(still)


async def test_h7_only_the_person_can_unsave(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        mine = save(ravi, job_ids(ravi, marker)[0])
        with signed_in_client("meera@example.com") as meera:
            stranger = unsave(meera, mine)
        ravi.cookies.clear()
        signed_out = unsave(ravi, mine)
    with signed_in_client("ravi@example.com") as ravi:
        assert unsave(ravi, mine).status_code == 204  # leave nothing behind
    assert (stranger.status_code, stranger.json()["error"]["code"]) == (404, "not_found")
    assert signed_out.status_code == 401


async def test_co_trk_01_the_database_never_lets_the_app_delete_a_real_application(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        app = move(client, save(client, job_ids(client, marker)[0]), "applied")
    with psycopg.connect(admin_db) as conn:
        owner = conn.execute(
            "SELECT user_id, workspace_id FROM applications WHERE id = %s", (app["id"],)
        ).fetchone()
    assert owner is not None
    # As the app's own role, without the service's checks: the delete touches nothing.
    async with scoped_tx(app_pool, user_id=owner[0], workspace_id=owner[1]) as conn:
        cur = await conn.execute("DELETE FROM applications WHERE id = %s", (app["id"],))
        deleted = cur.rowcount
    assert deleted == 0


async def test_co_trk_01_a_receipt_or_linked_mail_keeps_the_job(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        receipted, mailed, suggested = (save(client, job) for job in job_ids(client, marker))
        added = client.post(
            f"/api/v1/applications/{receipted['id']}/receipts/text",
            json={"text": "Thank you for applying to Example Health."},
        )
        assert added.status_code == 201, added.text
        with psycopg.connect(admin_db, autocommit=True) as conn:
            owner = conn.execute(
                "SELECT workspace_id, user_id FROM applications WHERE id = %s", (mailed["id"],)
            ).fetchone()
            assert owner is not None
            mail = conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                " subject, received_at, application_id)"
                " VALUES (%s, %s, %s, 'jobs@example.com', 'Your application', now(), %s)"
                " RETURNING id",
                (*owner, f"unsave-{mailed['id']}", mailed["id"]),
            ).fetchone()
            other = conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                " subject, received_at) VALUES (%s, %s, %s, 'jobs@example.com', 'Hi', now())"
                " RETURNING id",
                (*owner, f"unsave-s-{suggested['id']}"),
            ).fetchone()
            assert mail is not None
            assert other is not None
            conn.execute(
                "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, application_id,"
                " kind) VALUES (%s, %s, %s, %s, 'link')",
                (*owner, other[0], suggested["id"]),
            )
        refused = [unsave(client, a) for a in (receipted, mailed, suggested)]
        receipts = client.get(f"/api/v1/applications/{receipted['id']}/receipts").json()
    for answer in refused:
        assert (answer.status_code, answer.json()["error"]["code"]) == (
            409,
            "application_has_history",
        )
    assert len(receipts["items"]) == 1
    with psycopg.connect(admin_db) as conn:
        linked = conn.execute(
            "SELECT application_id FROM mail_messages WHERE id = %s", (mail[0],)
        ).fetchone()
        kept = conn.execute(
            "SELECT count(*) FROM mail_suggestions WHERE application_id = %s", (suggested["id"],)
        ).fetchone()
    assert linked == (UUID(mailed["id"]),)
    assert kept == (1,)


async def test_co_trk_01_a_contact_call_or_referral_keeps_the_job(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        contacted, called, referred = (save(client, job) for job in job_ids(client, marker))
        with psycopg.connect(admin_db, autocommit=True) as conn:
            owner = conn.execute(
                "SELECT workspace_id, user_id FROM applications WHERE id = %s", (contacted["id"],)
            ).fetchone()
            assert owner is not None
            contact = conn.execute(
                "INSERT INTO contacts (workspace_id, user_id, role, private_enc)"
                " VALUES (%s, %s, 'other', 'x') RETURNING id",
                owner,
            ).fetchone()
            assert contact is not None
            call = conn.execute(
                "INSERT INTO calls (workspace_id, user_id, contact_id, called_at, private_enc)"
                " VALUES (%s, %s, %s, now(), 'x') RETURNING id",
                (*owner, contact[0]),
            ).fetchone()
            assert call is not None
            conn.execute(
                "INSERT INTO contact_applications (workspace_id, user_id, contact_id,"
                " application_id) VALUES (%s, %s, %s, %s)",
                (*owner, contact[0], contacted["id"]),
            )
            conn.execute(
                "INSERT INTO call_applications (workspace_id, user_id, call_id, application_id)"
                " VALUES (%s, %s, %s, %s)",
                (*owner, call[0], called["id"]),
            )
            conn.execute(
                "INSERT INTO referral_asks (workspace_id, user_id, contact_id, asked_on,"
                " private_enc, application_id) VALUES (%s, %s, %s, now(), 'x', %s)",
                (*owner, contact[0], referred["id"]),
            )
        refused = [unsave(client, a) for a in (contacted, called, referred)]
    for answer in refused:
        assert (answer.status_code, answer.json()["error"]["code"]) == (
            409,
            "application_has_history",
        )
    with psycopg.connect(admin_db) as conn:
        links = [
            conn.execute(query, (app["id"],)).fetchone()
            for query, app in (
                ("SELECT count(*) FROM contact_applications WHERE application_id = %s", contacted),
                ("SELECT count(*) FROM call_applications WHERE application_id = %s", called),
                ("SELECT count(*) FROM referral_asks WHERE application_id = %s", referred),
            )
        ]
    assert links == [(1,), (1,), (1,)]


def test_co_trk_01_every_table_pointing_at_applications_is_checked(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT conrelid::regclass::text FROM pg_constraint"
                " WHERE confrelid = 'applications'::regclass AND contype = 'f'"
            ).fetchall()
        }
    checked = inspect.getsource(repo.delete_saved)
    # A new table that points at applications must block an unsave too (or be cascaded on purpose).
    assert tables, "found no foreign keys to applications"
    assert sorted(t for t in tables if f"FROM {t} " not in checked) == []

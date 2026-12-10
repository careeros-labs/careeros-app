# ruff: noqa: E501  (the SQL strings are one statement each, easier to read unbroken)
"""The answers CareerOS prepared when a run is marked submitted in the review queue (CO-APP-10): saved
once, sealed with the person's own key, never re-derived. A plain stage move saves nothing.
Fictional people and answers only."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from tests.account.test_account import KEK, me, work_all
from tests.autopilot.test_runs import (
    GOOD,
    RUNS,
    application_of,
    careful,
    fresh_email,
    post_jobs,
    prepare,
    wants,
)
from tests.conftest import as_role
from tests.platform.test_shared_workspace import team  # noqa: F401 (fixture)
from tests.receipts.test_receipts import move, receipts
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

RATE = "$80/hr C2C"


def answered(client: TestClient) -> None:
    profile = client.get("/api/v1/profiles").json()[0]
    base = f"/api/v1/profiles/{profile['id']}/answers"
    assert client.put(f"{base}/desired_rate", json={"answer": RATE}).status_code == 200
    legal = {"answer": True, "consent": True}
    assert client.put(f"{base}/authorized_to_work", json=legal).status_code == 200


def submit(client: TestClient, run: dict[str, Any]) -> Any:
    return client.patch(
        f"{RUNS}/{run['id']}", json={"state": "submitted"}, headers={"If-Match": '"1"'}
    )


async def one_run(ingest_pool: AsyncConnectionPool, client: TestClient) -> dict[str, Any]:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    wants(client, marker)
    careful(client)
    answered(client)
    run: dict[str, Any] = prepare(client)["items"][0]
    return run


def prepared(client: TestClient, run: dict[str, Any]) -> list[dict[str, Any]]:
    app = application_of(client, run["job"]["id"])
    assert app is not None
    out: list[dict[str, Any]] = receipts(client, app).json()["answers_prepared"]
    return out


async def test_co_app_10_marking_applied_in_the_queue_saves_the_answers_as_they_were(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        run = await one_run(ingest_pool, client)
        assert submit(client, run).status_code == 200
        profile = client.get("/api/v1/profiles").json()[0]
        base = f"/api/v1/profiles/{profile['id']}/answers"
        # The bank changes after the click: the saved snapshot must not.
        assert client.put(f"{base}/desired_rate", json={"answer": "$99/hr"}).status_code == 200
        assert client.delete(f"{base}/authorized_to_work").status_code == 204
        got = prepared(client, run)
        user_id, _ = me(client)
    by_question = {a["question"]: a for a in got}
    assert set(by_question) == {
        "What is your desired hourly rate?",
        "Are you legally authorized to work in the United States?",
    }
    assert by_question["What is your desired hourly rate?"]["answer"] == RATE
    assert by_question["What is your desired hourly rate?"]["legal"] is False
    legal = by_question["Are you legally authorized to work in the United States?"]
    assert (legal["answer"], legal["legal"], legal["source"]) == ("Yes", True, "review_queue")
    assert legal["prepared_at"]
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT answers_enc, count FROM application_answers_prepared WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    assert row is not None
    assert row[1] == 2
    assert RATE.encode() not in bytes(row[0])  # sealed: no plain text in the row


async def test_co_app_10_a_plain_stage_move_saves_no_answers(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        run = await one_run(ingest_pool, client)
        made = client.post("/api/v1/applications", json={"job_id": run["job"]["id"]}).json()
        move(client, made, "applied")
        got = receipts(client, made).json()
        user_id, _ = me(client)
    assert got["answers_prepared"] == []
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT count(*) FROM application_answers_prepared WHERE user_id = %s", (user_id,)
        ).fetchone()
    assert row == (0,)


async def test_co_app_10_a_teammate_and_another_person_never_read_the_answers(
    ingest_pool: AsyncConnectionPool,
    admin_db: str,
    team: tuple[str, str],  # noqa: F811
) -> None:
    asha, sam = team
    with signed_in_client(asha) as client:
        run = await one_run(ingest_pool, client)
        assert submit(client, run).status_code == 200
        app = application_of(client, run["job"]["id"])
        user_id, workspace_id = me(client)
    assert app is not None
    with signed_in_client(sam) as other:
        assert receipts(other, app).status_code == 404
    with signed_in_client(fresh_email()) as stranger:
        assert receipts(stranger, app).status_code == 404
    # Database level: Sam, in Asha's workspace, as the app role, sees no row.
    sam_id = UUID(str(_user_id(admin_db, sam)))
    with psycopg.connect(as_role("careeros_app"), autocommit=True) as conn:
        conn.execute(
            "SELECT set_config('app.user_id', %s, false), set_config('app.workspace_id', %s, false)",
            (str(sam_id), str(workspace_id)),
        )
        seen = conn.execute("SELECT count(*) FROM application_answers_prepared").fetchone()
    assert seen == (0,)
    assert user_id != sam_id


def _user_id(admin_db: str, email: str) -> Any:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
    assert row is not None
    return row[0]


async def test_co_app_10_the_export_holds_the_answers_opened(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool
) -> None:
    with signed_in_client(fresh_email()) as client:
        run = await one_run(ingest_pool, client)
        assert submit(client, run).status_code == 200
        user_id, workspace_id = me(client)
    data = json.loads(
        await build_export(app_pool, KEK, Principal(user_id, workspace_id, b""), datetime.now(UTC))
    )
    kept = [r for r in data["receipts"] if r["kind"] == "answers_prepared"]
    assert len(kept) == 1
    assert RATE in [a["answer"] for a in kept[0]["body"]]


def count(admin_db: str, user_id: UUID) -> Any:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT count(*) FROM application_answers_prepared WHERE user_id = %s", (user_id,)
        ).fetchone()


async def test_co_app_10_deleting_the_application_removes_its_answers(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        run = await one_run(ingest_pool, client)
        assert submit(client, run).status_code == 200
        app = application_of(client, run["job"]["id"])
        user_id, _ = me(client)
    assert app is not None
    assert count(admin_db, user_id) == (1,)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM applications WHERE id = %s", (app["id"],))
    assert count(admin_db, user_id) == (0,)


async def test_co_app_10_deleting_the_account_removes_the_answers(
    ingest_pool: AsyncConnectionPool,
    admin_db: str,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        run = await one_run(ingest_pool, client)
        assert submit(client, run).status_code == 200
        user_id, _ = me(client)
        assert count(admin_db, user_id) == (1,)
        assert client.delete("/api/v1/me").status_code == 202
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "UPDATE account_deletions SET due_at = now() - interval '1 second'"
                " WHERE user_id = %s",
                (user_id,),
            )
        await work_all(app_pool, queue_pool)
    assert count(admin_db, user_id) == (0,)

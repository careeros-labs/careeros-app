"""Apply metrics (CO-AUTO-18) over the API: per day and per job source, how many runs were
prepared, needed the person (and why), were skipped for safety (and why), were marked submitted,
and were confirmed by a confirmation mail or a pasted confirmation. Counts always carry their
denominator; a rate only from 10 submitted. No automatic submits exist yet. Fictional data only."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.autopilot.test_runs import GOOD, RUNS, careful, fresh_email, post_jobs, prepare, wants
from tests.platform.test_shared_workspace import team  # noqa: F401  (fixture)
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

URL = "/api/v1/autopilot/metrics"


def submit(client: TestClient, run: dict[str, Any]) -> None:
    done = client.patch(
        f"{RUNS}/{run['id']}", json={"state": "submitted"}, headers={"If-Match": '"1"'}
    )
    assert done.status_code == 200, done.text


def application_of(client: TestClient, run: dict[str, Any]) -> str:
    items = client.get("/api/v1/applications", params={"limit": 100}).json()["items"]
    found: str = next(a["id"] for a in items if a["job"]["id"] == run["job"]["id"])
    return found


def test_co_auto_18_metrics_need_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401


async def test_co_auto_18_counts_with_their_denominators_by_source_and_reason(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {
            "mailed": GOOD,
            "pasted": GOOD,
            "plain": GOOD,
            "legal": f"{GOOD} Active Secret clearance required.",
            "scam": f"{GOOD} You must pay a fee of $50 for the starter kit.",
        },
    )
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=10, company_cap=10)
        made = {item["job"]["title"].split()[-1]: item for item in prepare(client)["items"]}
        for name in ("mailed", "pasted", "plain"):
            submit(client, made[name])
        me = client.get("/api/v1/me").json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                " subject, received_at, category, application_id)"
                " VALUES (%s, %s, %s, 'no-reply@example.com', 'Thank you for applying', now(),"
                " 'confirmation', %s)",
                (
                    me["workspace_id"],
                    me["id"],
                    f"m-{uuid7().hex}",
                    application_of(client, made["mailed"]),
                ),
            )
        pasted = client.post(
            f"/api/v1/applications/{application_of(client, made['pasted'])}/receipts/text",
            json={"text": "Thank you, Lina. We received your application."},
        )
        assert pasted.status_code == 201, pasted.text
        body = client.get(URL).json()
    assert body["days"] == 30
    assert body["auto_submits"] == "No automatic submits yet."
    (row,) = [r for r in body["rows"] if r["source"] == "lever"]
    assert (row["prepared"], row["submitted"], row["confirmed"]) == (5, 3, 2)
    assert row["confirmed_text"] == "2 of 3 confirmed"
    assert row["confirmation_rate"] is None  # fewer than 10 submitted
    assert row["needs_you"] == {"legal_question": 1}
    assert row["skipped_for_safety"] == {"possible_scam": 1}
    assert body["not_counted"] == ["duplicate postings left out by Prepare"]


async def test_co_auto_18_a_rate_shows_only_from_10_submitted(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {f"j{n}": GOOD for n in range(10)})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client, daily_cap=10, company_cap=10)
        for run in prepare(client)["items"]:
            submit(client, run)
        body = client.get(URL).json()
    (row,) = [r for r in body["rows"] if r["source"] == "lever"]
    assert (row["submitted"], row["confirmed"], row["confirmation_rate"]) == (10, 0, 0.0)


def test_co_auto_18_another_persons_runs_never_count(world: object) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL).json()
    assert body["rows"] == []


async def test_h7_a_teammates_confirmation_mail_never_confirms_your_run(
    ingest_pool: AsyncConnectionPool,
    admin_db: str,
    team: tuple[str, str],  # noqa: F811
) -> None:
    """mail_messages links an application by (id, workspace) only, so a teammate's mail can point
    at your application; it must not count as your confirmation."""
    asha, sam = team
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(asha) as client:
        wants(client, marker)
        careful(client)
        (run,) = prepare(client)["items"]
        submit(client, run)
        app_id = application_of(client, run)
        me = client.get("/api/v1/me").json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            sams = conn.execute("SELECT id FROM users WHERE email = %s", (sam,)).fetchone()
            assert sams is not None
            conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                " subject, received_at, category, application_id)"
                " VALUES (%s, %s, %s, 'no-reply@example.com', 'Thank you for applying', now(),"
                " 'confirmation', %s)",
                (me["workspace_id"], sams[0], f"m-{uuid7().hex}", app_id),
            )
        body = client.get(URL).json()
    (row,) = [r for r in body["rows"] if r["source"] == "lever"]
    assert (row["submitted"], row["confirmed"]) == (1, 0)

"""A vendor's facts from the person's own mail and applications: when they last wrote, how many
jobs they sent in 30 days, how fast they answered, and how many submissions reached an interview.
Never a rating: only counts, and a median only once there are enough answers."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.network.test_vendors import log_rtr, unique
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.trust.test_vendor_trust_api import fresh

pytestmark = pytest.mark.anyio
URL = "/api/v1/network/vendors"


def add_job_mail(admin_db: str, who: Person, sender: str, job_id: str, at: datetime) -> None:
    """One vendor requirement mail that carried one job."""
    provider = uuid7().hex
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
            " received_at, kind) VALUES (%s, %s, %s, %s, 'C2C role', %s, 'vendor_requirement')",
            (who.workspace_id, who.user_id, provider, sender, at),
        )
        conn.execute(
            "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id, kind,"
            " sender_email, arrived_at) VALUES (%s, %s, %s, %s, 'vendor_requirement', %s, %s)",
            (job_id, provider, who.workspace_id, who.user_id, sender, at),
        )


def vendor(client: TestClient, name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(v for v in client.get(URL).json()["items"] if v["name"] == name)
    return found


def move(client: TestClient, app: dict[str, Any], stage: str) -> dict[str, Any]:
    moved = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{app["version"]}"'},
    )
    assert moved.status_code == 200, moved.text
    body: dict[str, Any] = moved.json()
    return body


async def test_f3_vendor_mail_last_contact_and_jobs_in_30_days(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    name = unique("Apex Staffing")
    domain = f"{name.lower().replace(' ', '')}.example"
    marker = await seed(ingest_pool)
    now = datetime.now(UTC).replace(microsecond=0)
    with signed_in_client(email) as client:
        jobs = [
            j["id"] for j in client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        ]
        client.post(URL, json={"name": name})
        add_job_mail(admin_db, ravi, f"sam@{domain}", jobs[0], now - timedelta(days=2))
        add_job_mail(admin_db, ravi, f"lina@mail.{domain}", jobs[1], now - timedelta(hours=5))
        add_job_mail(admin_db, ravi, f"sam@{domain}", jobs[2], now - timedelta(days=40))  # too old
        add_job_mail(admin_db, ravi, "someone@other.example", jobs[0], now)  # not this vendor
        mail = vendor(client, name)["mail"]
    assert datetime.fromisoformat(mail["last_at"]) == now - timedelta(hours=5)
    assert mail["jobs_30d"] == 2


async def test_f3_a_vendor_with_no_mail_has_empty_mail_facts(admin_db: str) -> None:
    email, _ = fresh(admin_db, "Ravi")
    name = unique("Quiet Vendor")
    with signed_in_client(email) as client:
        client.post(URL, json={"name": name})
        found = vendor(client, name)
    assert found["mail"] == {
        "last_at": None,
        "jobs_30d": 0,
        "median_reply_hours": None,
        "replies_timed": 0,
    }
    assert found["scorecard"]["interviews"] == 0


async def test_f3_interviews_count_and_reply_time_waits_for_five_answers(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    email, _ = fresh(admin_db, "Ravi")
    name = unique("Bright Path")
    markers = [await seed(ingest_pool), await seed(ingest_pool)]
    with signed_in_client(email) as client:
        jobs = [
            j
            for m in markers
            for j in client.get("/api/v1/jobs/search", params={"q": m}).json()["items"]
        ]
        apps = []
        for job in jobs[:5]:
            log_rtr(client, vendor=name, title=job["title"], job_id=job["id"])
            app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
            apps.append(move(client, app, "applied"))
        move(client, apps[0], "interview")  # an answer that reached an interview
        for app in apps[1:4]:
            move(client, app, "screening")  # three more answers
        four = vendor(client, name)
        move(client, apps[4], "rejected")  # a no is an answer too: now five
        five = vendor(client, name)
    assert four["scorecard"]["submissions"] == 5
    assert four["scorecard"]["interviews"] == 1
    # Fewer than five timed answers: no median, only the count.
    assert (four["mail"]["median_reply_hours"], four["mail"]["replies_timed"]) == (None, 4)
    assert five["mail"]["replies_timed"] == 5
    assert five["mail"]["median_reply_hours"] is not None
    assert 0 <= five["mail"]["median_reply_hours"] < 1  # all answered within this test

"""A workspace with two members (book plan/current.md, the two 9 Dec open items): each person sees,
opens and exports only their own personal rows. A teammate's sealed row is sealed with the
teammate's key, which only they may read, so it is never read at all instead of failing with 500.
Captured jobs stay shared by the workspace (they have no owner)."""

import json
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.account.test_account import fill_account, fresh_email, work_all
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

FAST = {"name": "Fast", "filters": {"q": "data"}, "notify": True, "fast_lane": True}
SAMS = ("Ask about the end client.", "Lina will call on Friday.", "Sam's RTR note", "Sam's offer")


@pytest.fixture
def team(admin_db: str) -> tuple[str, str]:
    """Asha (owner) and Sam (member) in one workspace; returns their emails. Sign-in opens only a
    personal workspace, so this one is personal by kind and stands in for a team."""
    asha, sam = fresh_email(), fresh_email()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        workspace = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Team') RETURNING id"
        ).fetchone()
        assert workspace is not None
        for email, role in ((asha, "owner"), (sam, "member")):
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id", (email, role)
            ).fetchone()
            assert user is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, %s)",
                (workspace[0], user[0], role),
            )
    return asha, sam


def sams_records(client: Any, marker: str) -> dict[str, Any]:
    """Everything fill_account makes, plus an RTR and an offer with sealed notes."""
    filled = fill_account(client, marker)
    rtr = client.post(
        "/api/v1/rtr",
        json={"vendor": "Apex", "title": "SRE", "notes": "Sam's RTR note"},
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert rtr.status_code == 201, rtr.text
    offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "80"}).json()
    noted = client.patch(f"/api/v1/offers/{offer['id']}", json={"notes": "Sam's offer"})
    assert noted.status_code == 200, noted.text
    assert client.post("/api/v1/saved-searches", json=FAST).status_code == 201
    vendor = client.post("/api/v1/network/vendors", json={"name": "Example Staffing"})
    assert vendor.status_code == 201, vendor.text
    rounds = client.get(f"/api/v1/applications/{filled['application']['id']}/rounds").json()
    return {**filled, "round_id": rounds["items"][0]["id"], "rtr": rtr.json(), "offer": offer}


def ids(answer: Any) -> set[str]:
    assert answer.status_code == 200, answer.text
    body = answer.json()
    return {item["id"] for item in (body["items"] if isinstance(body, dict) else body)}


async def test_a_teammate_never_sees_or_opens_your_personal_rows(
    ingest_pool: AsyncConnectionPool, team: tuple[str, str]
) -> None:
    asha, sam = team
    marker = await seed(ingest_pool)
    with signed_in_client(sam) as client:
        sams = sams_records(client, marker)
    with signed_in_client(asha) as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        # The same job Sam tracks: Asha gets her own application, not Sam's.
        mine = client.post("/api/v1/applications", json={"job_id": job["id"]})
        assert mine.status_code == 201, mine.text
        added = client.post(
            f"/api/v1/applications/{mine.json()['id']}/rounds",
            json={
                "round_type": "vendor_screen",
                "starts_at": "2027-03-17T10:00:00-05:00",
                "other_tz": "America/Chicago",
            },
        )
        assert added.status_code == 201, added.text
        # Things Sam has one of per person: each gives Asha her own, never a clash or Sam's row.
        profile = client.post("/api/v1/profiles", json={"name": "Asha roles"})
        assert (profile.status_code, profile.json()["is_default"]) == (201, True), profile.text
        same_file = pdf_with_lines("Lina Example", "Spark and Kafka")
        resume = client.post("/api/v1/resumes", files={"file": ("a.pdf", same_file, "x")})
        assert resume.status_code == 201, resume.text
        fast = client.post("/api/v1/saved-searches", json=FAST)
        assert fast.status_code == 201, fast.text
        vendor = client.post("/api/v1/network/vendors", json={"name": "Example Staffing"})
        assert vendor.status_code == 201, vendor.text
        rounds = client.get("/api/v1/interviews", params={"upcoming": True})
        applications = client.get("/api/v1/applications")
        timeline = client.get(f"/api/v1/applications/{sams['application']['id']}/timeline")
        sams_round = client.get(f"/api/v1/rounds/{sams['round_id']}")
        rtrs = client.get("/api/v1/rtr")
        offers = client.get("/api/v1/offers")
        resumes = client.get("/api/v1/resumes")
        profiles = client.get("/api/v1/profiles")
        searches = client.get("/api/v1/saved-searches")
        vendors = client.get("/api/v1/network/vendors")
    assert ids(rounds) == {added.json()["id"]}
    assert ids(applications) == {mine.json()["id"]}
    assert (timeline.status_code, sams_round.status_code) == (404, 404)
    assert ids(rtrs) == set()
    assert ids(offers) == set()
    assert ids(resumes) == {resume.json()["id"]}
    assert ids(profiles) == {profile.json()["id"]}
    assert ids(searches) == {fast.json()["id"]}
    assert ids(vendors) == {vendor.json()["id"]}


async def test_download_everything_holds_only_your_own_rows(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    team: tuple[str, str],
) -> None:
    asha, sam = team
    marker = await seed(ingest_pool)
    with signed_in_client(sam) as client:
        sams_records(client, marker)
    with signed_in_client(asha) as client:
        export = client.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        ready = client.get(f"/api/v1/me/exports/{export['id']}").json()
        file = client.get(f"/api/v1/me/exports/{export['id']}/file")
    assert ready["status"] == "ready", ready
    assert file.status_code == 200, file.text
    data = json.loads(file.content)
    assert data["account"]["email"] == asha
    for section in ("profiles", "resumes", "applications", "saved_searches"):
        assert data[section] == [], section
    text = file.content.decode()
    assert not [words for words in SAMS if words in text]

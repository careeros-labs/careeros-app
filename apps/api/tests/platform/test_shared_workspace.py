"""A workspace with two members (book plan/current.md, the two 9 Dec open items): each person sees,
opens and exports only their own personal rows. A teammate's sealed row is sealed with the
teammate's key, which only they may read, so it is never read at all instead of failing with 500.
Jobs a person captured are theirs too (jobs.captured_by)."""

import importlib.util
import json
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.account.test_account import fill_account, fresh_email, work_all
from tests.conftest import API_DIR
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

FAST = {"name": "Fast", "filters": {"q": "data"}, "notify": True, "fast_lane": True}
SAMS = (
    "Ask about the end client.",
    "Lina will call on Friday.",
    "Sam's RTR note",
    "Sam's offer",
    "Sam's Mutual",
)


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
    cover = {"kind": "cyber", "insurer": "Sam's Mutual", "limit_amount": "50000"}
    policy = client.post("/api/v1/insurance/policies", json=cover | {"expires_on": "2027-06-30"})
    assert policy.status_code == 201, policy.text
    rounds = client.get(f"/api/v1/applications/{filled['application']['id']}/rounds").json()
    contact = client.get("/api/v1/contacts").json()["items"][0]
    return {
        **filled,
        "round_id": rounds["items"][0]["id"],
        "rtr": rtr.json(),
        "offer": offer,
        "contact_id": contact["id"],
        "policy_id": policy.json()["id"],
    }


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
        contacts = client.get("/api/v1/contacts")
        referrals = client.get("/api/v1/referrals")
        sams_contact = client.get(f"/api/v1/contacts/{sams['contact_id']}")
        sams_calls = client.get(f"/api/v1/contacts/{sams['contact_id']}/calls")
        policies = client.get("/api/v1/insurance/policies")
        sams_policy = client.get(f"/api/v1/insurance/policies/{sams['policy_id']}")
    assert ids(rounds) == {added.json()["id"]}
    assert ids(applications) == {mine.json()["id"]}
    assert (timeline.status_code, sams_round.status_code) == (404, 404)
    assert ids(rtrs) == set()
    assert ids(offers) == set()
    assert ids(resumes) == {resume.json()["id"]}
    assert ids(profiles) == {profile.json()["id"]}
    assert ids(searches) == {fast.json()["id"]}
    assert ids(vendors) == {vendor.json()["id"]}
    assert ids(contacts) == set()
    assert ids(referrals) == set()
    assert (sams_contact.status_code, sams_calls.status_code) == (404, 404)
    assert (ids(policies), sams_policy.status_code) == (set(), 404)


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
    sections = ("profiles", "resumes", "applications", "saved_searches", "captured_jobs")
    for section in (*sections, "contacts", "calls", "referrals", "journal"):
        assert data[section] == [], section
    text = file.content.decode()
    assert not [words for words in SAMS if words in text]


async def test_a_captured_job_is_the_capturers_own(
    ingest_pool: AsyncConnectionPool, team: tuple[str, str]
) -> None:
    asha, sam = team
    page = {"url": f"https://careers.example.com/{uuid7().hex}", "posting": {"title": "Captured"}}
    with signed_in_client(sam) as client:
        sams = client.post("/api/v1/jobs/capture", json=page)
        assert sams.status_code == 201, sams.text
    with signed_in_client(asha) as client:
        seen = client.get(f"/api/v1/jobs/{sams.json()['id']}")
        mine = client.post("/api/v1/jobs/capture", json=page)
        again = client.post("/api/v1/jobs/capture", json=page)
    assert seen.status_code == 404
    # The same page gives Asha her own job, and capturing it again finds hers.
    assert mine.status_code == 201, mine.text
    assert mine.json()["id"] != sams.json()["id"]
    assert (again.status_code, again.json()["id"]) == (200, mine.json()["id"])


def test_existing_private_jobs_go_to_their_workspaces_only_member(admin_db: str) -> None:
    """0119's backfill: a one-member workspace's private job gets that member; a job in a
    workspace with two members keeps NULL (hidden from the app) rather than a guessed owner."""
    path = API_DIR / "migrations" / "versions" / "0119_captured_by.py"
    spec = importlib.util.spec_from_file_location("m0119", path)
    assert spec is not None
    assert spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    jobs = []
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for members in (1, 2):
            workspace = conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('team', 'Old') RETURNING id"
            ).fetchone()
            assert workspace is not None
            people = []
            for _ in range(members):
                user = conn.execute(
                    "INSERT INTO users (email, name) VALUES (%s, 'Old') RETURNING id",
                    (fresh_email(),),
                ).fetchone()
                assert user is not None
                conn.execute(
                    "INSERT INTO memberships (workspace_id, user_id, role)"
                    " VALUES (%s, %s, 'owner')",
                    (workspace[0], user[0]),
                )
                people.append(user[0])
            job = conn.execute(
                "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
                " content_hash, first_seen_at, last_seen_at, owner_workspace_id)"
                " VALUES ('capture', %s, 'https://example.com', 'Old', '', '{}', '\\x00',"
                " now(), now(), %s) RETURNING id",
                (uuid7().hex, workspace[0]),
            ).fetchone()
            assert job is not None
            jobs.append((job[0], people))
        conn.execute(migration.BACKFILL)
        owners = [
            conn.execute("SELECT captured_by FROM jobs WHERE id = %s", (job_id,)).fetchone()
            for job_id, _ in jobs
        ]
    assert owners == [(jobs[0][1][0],), (None,)]


def test_teammates_may_use_the_same_idempotency_key_for_a_call(team: tuple[str, str]) -> None:
    """A key is the person's own: a teammate's call with the same key is a new call, not a 500."""
    key = str(uuid7())
    made = []
    for email in team:
        with signed_in_client(email) as client:
            contact = client.post(
                "/api/v1/contacts", json={"name": "Priya Example", "role": "recruiter"}
            )
            assert contact.status_code == 201, contact.text
            made.append(
                client.post(
                    f"/api/v1/contacts/{contact.json()['id']}/calls",
                    json={"called_at": "2026-12-09T15:00:00Z"},
                    headers={"Idempotency-Key": key},
                )
            )
    assert [m.status_code for m in made] == [201, 201], [m.text for m in made]
    assert made[0].json()["id"] != made[1].json()["id"]

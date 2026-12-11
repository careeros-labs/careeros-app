"""The RTR ledger: log each right-to-represent once, warn before a second vendor takes the same
opening, keep the signed text unchanged, and keep it private."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.platform.db import make_pool
from careeros_api.platform.errors import RtrConflictError
from careeros_api.rtr import service
from careeros_api.rtr.schemas import RtrIn
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

URL = "/api/v1/rtr"
KEK = crypto.load_kek(Settings(data_key=DATA_KEY))


def client_name() -> str:
    """Each test its own end client: the ledger is never wiped between tests."""
    return f"Example Bank {uuid7().hex[-8:]}"


def log(client: TestClient, key: str | None = None, **fields: Any) -> Any:
    return client.post(URL, json=fields, headers={"Idempotency-Key": key or str(uuid7())})


def test_co_rtr_01_log_an_rtr_and_find_it(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        made = log(
            client,
            vendor="Apex Staffing",
            prime_vendor="Prime One",
            end_client=bank,
            title="Python Developer",
            rate_per_hour="70.00",
            tax_term="c2c",
            rtr_text="I allow Apex Staffing to represent me for Python Developer at the client.",
        )
        listed = client.get(URL, params={"end_client": bank.upper() + ", Inc."}).json()
        one = client.get(f"{URL}/{made.json()['id']}")
    assert made.status_code == 201, made.text
    rtr = made.json()
    assert (rtr["status"], rtr["client_unknown"], rtr["blanket"]) == ("active", False, False)
    assert rtr["rate_per_hour"] == "70.00"
    assert (
        # The app counts days in UTC; signed_at comes back in the database's own time zone.
        rtr["expires_on"]
        == (
            datetime.fromisoformat(rtr["signed_at"]).astimezone(UTC).date() + timedelta(90)
        ).isoformat()
    )
    assert [r["id"] for r in listed["items"]] == [rtr["id"]]
    assert one.json() == rtr


def test_co_rtr_01_same_key_logs_once(world: World) -> None:
    bank, key = client_name(), str(uuid7())
    with signed_in_client("ravi@example.com") as client:
        first = log(client, key, vendor="Apex Staffing", end_client=bank, title="Data Engineer")
        again = log(client, key, vendor="Apex Staffing", end_client=bank, title="Data Engineer")
        changed = log(client, key, vendor="Blue Vendor", end_client=bank, title="Data Engineer")
        listed = client.get(URL, params={"end_client": bank}).json()["items"]
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json()["id"] == again.json()["id"]
    assert changed.json()["error"]["code"] == "idempotency_key_reused"
    assert len(listed) == 1


def test_co_rtr_02_second_vendor_for_a_similar_title_is_warned(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        first = log(client, vendor="Apex Staffing", end_client=bank, title="Python Developer")
        second = log(
            client, vendor="Blue Vendor LLC", end_client=bank, title="Sr. Python Developer"
        )
        checked = client.post(
            f"{URL}/check",
            json={"vendor": "Blue Vendor", "end_client": bank, "title": "Python Dev"},
        )
        anyway = log(
            client,
            vendor="Blue Vendor LLC",
            end_client=bank,
            title="Sr. Python Developer",
            override_reason="Apex told me the client closed their req.",
        )
    assert second.status_code == 409
    error = second.json()["error"]
    assert error["code"] == "rtr_conflict"
    assert error["details"]["rtr_id"] == first.json()["id"]
    assert error["details"]["vendor"] == "Apex Staffing"
    assert error["details"]["can_override"] is True
    assert checked.json()["conflicts"] == []  # "dev" is not "developer": only clear matches warn
    assert anyway.status_code == 201
    assert anyway.json()["override_reason"] == "Apex told me the client closed their req."


def test_co_rtr_02_check_lists_the_holder_and_changes_nothing(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        held = log(client, vendor="Apex Staffing", end_client=bank, title="Data Engineer").json()
        checked = client.post(
            f"{URL}/check",
            json={"vendor": "Blue Vendor", "end_client": bank, "title": "Senior Data Engineer"},
        ).json()
        listed = client.get(URL, params={"end_client": bank}).json()["items"]
    assert [c["id"] for c in checked["conflicts"]] == [held["id"]]
    assert (checked["client_unknown"], checked["blocked"]) == (False, False)
    assert len(listed) == 1


def test_co_rtr_02_no_warning_for_the_same_vendor_or_another_role(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        log(client, vendor="Apex Staffing", end_client=bank, title="Python Developer")
        same_vendor = log(
            client, vendor="apex staffing inc", end_client=bank, title="Python Developer"
        )
        other_role = log(client, vendor="Blue Vendor", end_client=bank, title="Java Developer")
        other_client = log(
            client, vendor="Blue Vendor", end_client=client_name(), title="Python Developer"
        )
    assert (same_vendor.status_code, other_role.status_code, other_client.status_code) == (
        201,
        201,
        201,
    )


def test_co_rtr_02_withdrawn_or_expired_rtrs_do_not_block(world: World) -> None:
    bank, old_bank = client_name(), client_name()
    long_ago = (datetime.now(UTC).date() - timedelta(days=200)).isoformat()
    with signed_in_client("ravi@example.com") as client:
        held = log(client, vendor="Apex Staffing", end_client=bank, title="QA Engineer").json()
        withdrawn = client.patch(f"{URL}/{held['id']}", json={"status": "withdrawn"})
        after = log(client, vendor="Blue Vendor", end_client=bank, title="QA Engineer")
        old = log(
            client,
            vendor="Apex Staffing",
            end_client=old_bank,
            title="QA Engineer",
            signed_at=f"{long_ago}T10:00:00Z",
        ).json()
        newer = log(client, vendor="Blue Vendor", end_client=old_bank, title="QA Engineer")
        expired = client.get(URL, params={"status": "expired", "end_client": old_bank}).json()
    assert withdrawn.json()["status"] == "withdrawn"
    assert after.status_code == 201
    assert old["status"] == "expired"
    assert newer.status_code == 201
    assert [r["id"] for r in expired["items"]] == [old["id"]]


async def test_co_rtr_02_same_opening_on_two_boards_is_blocked_without_a_client(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    marker = await seed(ingest_pool)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        found = conn.execute("SELECT title, id FROM jobs WHERE title LIKE %s", (f"%{marker}",))
        by_title: dict[str, UUID] = dict(found.fetchall())
        jobs = [
            by_title[f"{t} {marker}"] for t in ("Java Developer", "React Engineer", "Data Analyst")
        ]
        opening = conn.execute(
            "INSERT INTO requisitions (title_key, first_seen_at) VALUES ('x', now()) RETURNING id"
        ).fetchone()
        assert opening is not None
        conn.execute(
            "UPDATE jobs SET requisition_id = %s WHERE id = ANY(%s)", (opening[0], jobs[:2])
        )
    with signed_in_client("ravi@example.com") as client:
        first = log(client, vendor="Apex Staffing", title="Java Developer", job_id=str(jobs[0]))
        same_job = client.post(
            f"{URL}/check", json={"vendor": "Blue", "title": "X", "job_id": str(jobs[0])}
        )
        twin = log(
            client,
            vendor="Blue Vendor",
            title="React Engineer",
            job_id=str(jobs[1]),
            override_reason="I am sure it is another opening.",
        )
        other = log(client, vendor="Blue Vendor", title="Data Analyst", job_id=str(jobs[2]))
    assert first.json()["client_unknown"] is True
    assert [c["id"] for c in same_job.json()["conflicts"]] == [first.json()["id"]]
    assert same_job.json()["blocked"] is True
    assert twin.json()["error"]["code"] == "rtr_conflict"
    assert twin.json()["error"]["details"]["can_override"] is False  # a reason never skips it
    assert other.status_code == 201


def test_co_rtr_03_check_flags_an_unknown_client(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        checked = client.post(f"{URL}/check", json={"vendor": "Apex", "title": "Python Developer"})
    body = checked.json()
    trust = body.pop("vendor_trust")  # other tests may log RTRs with Apex; no warning either way
    assert body == {
        "conflicts": [],
        "client_unknown": True,
        "blocked": False,
        "vendor_avoided": False,
        "avoid_reason": None,
        "same_job_hints": [],
    }
    assert trust["level"] in {"known", "unknown"}
    assert trust["summary"].startswith(f"Trust: {trust['level']} — ")


def test_co_rtr_04_the_signed_record_cannot_change_or_be_deleted(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        held = log(
            client, vendor="Apex", end_client=client_name(), title="SRE", rtr_text="Signed."
        ).json()
        reworded = client.patch(f"{URL}/{held['id']}", json={"rtr_text": "Changed."})
        noted = client.patch(f"{URL}/{held['id']}", json={"notes": "Called Apex on Monday."})
        deleted = client.delete(f"{URL}/{held['id']}")
        reactivated = client.patch(f"{URL}/{held['id']}", json={"status": "active"})
    assert reworded.status_code == 422
    assert (noted.json()["notes"], noted.json()["rtr_text"]) == (
        "Called Apex on Monday.",
        "Signed.",
    )
    assert deleted.status_code == 405
    assert reactivated.status_code == 422


def test_co_rtr_01_needs_a_key_sign_in_and_the_csrf_token(world: World) -> None:
    rtr = {"vendor": "Apex", "title": "SRE"}
    with signed_in_client("ravi@example.com") as client:
        no_key = client.post(URL, json=rtr)
        del client.headers["X-CSRF-Token"]
        no_csrf = log(client, **rtr)
        client.cookies.clear()
        signed_out = client.get(URL)
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert signed_out.status_code == 401


def test_h7_another_workspace_cannot_see_change_or_trip_on_an_rtr(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as ravi:
        held = log(ravi, vendor="Apex", end_client=bank, title="Python Developer").json()
    with signed_in_client("meera@example.com") as meera:
        listed = meera.get(URL, params={"end_client": bank}).json()["items"]
        read = meera.get(f"{URL}/{held['id']}")
        change = meera.patch(f"{URL}/{held['id']}", json={"status": "withdrawn"})
        mine = log(meera, vendor="Blue Vendor", end_client=bank, title="Python Developer")
    assert listed == []
    assert (read.status_code, change.status_code) == (404, 404)
    assert mine.status_code == 201


def test_co_rtr_05_list_pages_newest_signed_first(world: World) -> None:
    bank = client_name()
    with signed_in_client("ravi@example.com") as client:
        made = [
            log(
                client,
                vendor=f"Vendor {n}",
                end_client=bank,
                title=f"Role {n}",
                signed_at=f"2026-12-0{n}T09:00:00Z",
            ).json()["id"]
            for n in (1, 2, 3)
        ]
        first = client.get(URL, params={"end_client": bank, "limit": 2}).json()
        rest = client.get(URL, params={"end_client": bank, "cursor": first["next_cursor"]}).json()
    assert [r["id"] for r in first["items"] + rest["items"]] == made[::-1]
    assert rest["next_cursor"] is None


async def test_co_rtr_02_two_vendors_at_once_cannot_both_pass(world: World) -> None:
    # A person's session: an RTR is never made by a background task (CO-RTR-06).
    who = Principal(world.meera.user_id, world.meera.workspace_id, b"meera's session")
    bank = client_name()
    outcomes: list[str] = []

    async def take(pool: AsyncConnectionPool, vendor: str) -> None:
        try:
            await service.create_rtr(
                pool,
                KEK,
                who,
                RtrIn(vendor=vendor, end_client=bank, title="Data Engineer"),
                uuid7(),
            )
            outcomes.append("ok")
        except RtrConflictError:
            outcomes.append("conflict")

    pool = make_pool(as_role("careeros_app"), max_size=6)
    await pool.open()
    try:
        async with anyio.create_task_group() as group:
            for n in range(5):
                group.start_soon(take, pool, f"Vendor {n}")
    finally:
        await pool.close()
    assert sorted(outcomes) == ["conflict"] * 4 + ["ok"]


def test_co_rtr_04_signed_text_notes_and_reason_are_stored_sealed(
    admin_db: str, world: World
) -> None:
    secret = f"Ravi Kumar at 71 USD per hour {uuid7().hex}"
    with signed_in_client("ravi@example.com") as client:
        held = log(
            client,
            vendor="Apex",
            end_client=client_name(),
            title="SRE",
            rtr_text=secret,
            notes=secret,
            override_reason=secret,
        ).json()
        read = client.get(f"{URL}/{held['id']}").json()
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT t::text FROM rtr_records t WHERE id = %s", (held["id"],)
        ).fetchone()
    assert row is not None
    assert secret[-32:] not in row[0]
    assert (read["rtr_text"], read["notes"], read["override_reason"]) == (secret, secret, secret)


async def test_co_rtr_07_two_vendors_posting_one_opening_are_warned_by_likeness(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    """No client typed and no shared link or id: the two postings are alike enough to warn."""
    bank = client_name()
    text = f"End client: {bank}. Spring Boot. C2C or W2."
    markers = [await seed(ingest_pool, java_text=text) for _ in range(3)]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        ids = [
            conn.execute(
                "SELECT id FROM jobs WHERE title = %s", (f"Java Developer {m}",)
            ).fetchone()
            for m in markers
        ]
        jobs = [row[0] for row in ids if row is not None]
        conn.execute("UPDATE jobs SET title = 'Senior Java Developer' WHERE id = ANY(%s)", (jobs,))
        # The third copy is in another city: alike, but not enough to call it one opening.
        conn.execute(
            "UPDATE job_facts SET facts = jsonb_set(facts, '{location,value}', '[\"Austin, TX\"]')"
            " WHERE job_id = %s",
            (jobs[2],),
        )
    with signed_in_client("ravi@example.com") as client:
        first = log(
            client, vendor="Apex Staffing", title="Senior Java Developer", job_id=str(jobs[0])
        )
        twin = client.post(
            f"{URL}/check",
            json={
                "vendor": "Blue Vendor",
                "title": "Senior Java Developer",
                "job_id": str(jobs[1]),
            },
        )
        elsewhere = client.post(
            f"{URL}/check",
            json={
                "vendor": "Blue Vendor",
                "title": "Senior Java Developer",
                "job_id": str(jobs[2]),
            },
        )
        same_vendor = client.post(
            f"{URL}/check",
            json={
                "vendor": "Apex Staffing",
                "title": "Senior Java Developer",
                "job_id": str(jobs[1]),
            },
        )
    assert first.status_code == 201, first.text
    assert [c["id"] for c in twin.json()["conflicts"]] == [first.json()["id"]]
    assert twin.json()["blocked"] is False  # a likeness only warns; a reason can override it
    assert elsewhere.json()["conflicts"] == []
    assert same_vendor.json()["conflicts"] == []

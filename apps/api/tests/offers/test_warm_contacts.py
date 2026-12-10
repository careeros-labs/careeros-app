"""Who to contact before a contract ends: vendors and clients who helped the person before, the
most recent first, at most 10. Read only: nothing is sent; a short note is there to copy."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo
from psycopg_pool import AsyncConnectionPool

from tests.conftest import ADMIN_URL, TEST_DB, World
from tests.support.client import signed_in_client
from tests.support.jobs import seed


def someone(name: str) -> str:
    """A fresh person, so the list holds only this test's vendors."""
    return f"{name}-{uuid7().hex[-10:]}@example.com"


def contract(client: TestClient, ends_in: int, **offer: Any) -> Any:
    today = datetime.now(UTC).date()
    made = client.post(
        "/api/v1/offers",
        json={"tax_term": "c2c", "rate_amount": "85", "end_client": "Example Bank"} | offer,
    ).json()
    accepted = client.post(
        f"/api/v1/offers/{made['id']}/accept",
        json={
            "start_date": (today - timedelta(days=100)).isoformat(),
            "end_date": (today + timedelta(days=ends_in)).isoformat(),
        },
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert accepted.status_code == 201, accepted.text
    return accepted.json()


def log_rtr(client: TestClient, **fields: Any) -> Any:
    made = client.post("/api/v1/rtr", json=fields, headers={"Idempotency-Key": str(uuid7())})
    assert made.status_code == 201, made.text
    return made.json()


def warm(client: TestClient, contract_id: str) -> Any:
    got = client.get(f"/api/v1/contracts/{contract_id}/warm-contacts")
    assert got.status_code == 200, got.text
    return got.json()


@pytest.mark.anyio
async def test_f6_the_most_recent_positive_contact_comes_first(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(someone("lina")) as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]["id"]
        log_rtr(client, vendor="Apex Staffing", title="QA", signed_at="2026-03-03T09:00:00Z")
        log_rtr(
            client,
            vendor="Blue Talent",
            title="Data Engineer",
            end_client="Example Shop",
            signed_at="2026-06-01T09:00:00Z",
        )
        log_rtr(
            client,
            vendor="Lakeside Talent",
            title="Java",
            end_client="Example Air",
            job_id=job,
            signed_at="2026-01-10T09:00:00Z",
        )
        app = client.post("/api/v1/applications", json={"job_id": job}).json()
        moved = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": "interview"},
            headers={"If-Match": f'"{app["version"]}"'},
        )
        assert moved.status_code == 200, moved.text
        log_rtr(client, vendor="Shady Staffing", title="SRE", signed_at="2026-07-01T09:00:00Z")
        shady = next(
            v
            for v in client.get("/api/v1/network/vendors").json()["items"]
            if v["name"] == "Shady Staffing"
        )
        client.patch(f"/api/v1/network/vendors/{shady['id']}", json={"avoid": True})
        made = contract(client, 35, vendor_chain=["Prime Corp"])
        found = warm(client, made["id"])
    firms = [i["firm"] for i in found["items"]]
    # The contract's vendor is newest; the end client comes last although it is as new.
    assert firms == [
        "Prime Corp",
        "Lakeside Talent",
        "Blue Talent",
        "Apex Staffing",
        "Example Bank",
    ]
    assert "Shady Staffing" not in firms  # marked avoid
    by_firm = {i["firm"]: i for i in found["items"]}
    assert by_firm["Blue Talent"]["why"] == "RTR signed 1 Jun 2026 for Example Shop"
    assert by_firm["Blue Talent"]["last_contact"] == "2026-06-01"
    assert by_firm["Lakeside Talent"]["why"].startswith("Interview on ")
    assert by_firm["Lakeside Talent"]["why"].endswith(" for Example Air")
    assert by_firm["Apex Staffing"]["why"] == "RTR signed 3 Mar 2026 for QA"
    assert by_firm["Example Bank"]["why"] == (
        "Your client on this contract. Check your vendor agreement's non-solicitation clause"
        " before contacting them directly."
    )
    assert by_firm["Example Bank"]["caution"] == "non_solicitation"
    assert {by_firm[f]["caution"] for f in firms[:-1]} == {None}


def test_f6_the_client_keeps_its_caution_when_a_newer_lead_names_the_same_firm(
    world: World,
) -> None:
    with signed_in_client(someone("meera")) as client:
        made = contract(client, 35, vendor_chain=["Prime Corp"])
        # Later, the same bank sends a direct offer: a newer lead for the same firm.
        client.post(
            "/api/v1/offers",
            json={"tax_term": "w2", "rate_amount": "90", "vendor_chain": ["Example Bank"]},
        )
        log_rtr(client, vendor="Apex Staffing", title="QA", signed_at="2026-03-03T09:00:00Z")
        items = warm(client, made["id"])["items"]
    assert [i["firm"] for i in items] == ["Prime Corp", "Apex Staffing", "Example Bank"]
    assert items[-1]["caution"] == "non_solicitation"
    assert "non-solicitation clause" in items[-1]["why"]


def test_f6_the_4_to_6_week_window(world: World) -> None:
    with signed_in_client(someone("sam")) as client:
        seen = {days: warm(client, contract(client, days)["id"]) for days in (27, 28, 42, 43)}
    assert {d: (w["ends_in_days"], w["in_window"]) for d, w in seen.items()} == {
        27: (27, False),
        28: (28, True),
        42: (42, True),
        43: (43, False),
    }
    assert all(w["items"] for w in seen.values())  # it can be read any time before the end


def test_f6_an_ended_contract_lists_nobody(world: World) -> None:
    with signed_in_client(someone("arjun")) as client:
        made = contract(client, 30)
        client.patch(f"/api/v1/contracts/{made['id']}", json={"status": "ended"})
        found = warm(client, made["id"])
    assert (found["items"], found["note"], found["in_window"]) == ([], None, False)


def test_f6_never_more_than_10(world: World) -> None:
    with signed_in_client(someone("priya")) as client:
        for n in range(12):
            log_rtr(client, vendor=f"Vendor {n}", title="Java")
        found = warm(client, contract(client, 30)["id"])
    assert len(found["items"]) == 10
    assert "Example Bank" not in [i["firm"] for i in found["items"]]  # the client goes after


def test_f6_only_my_own_vendors_are_listed(world: World) -> None:
    with signed_in_client(someone("meera")) as other:
        log_rtr(other, vendor="Only Meera Staffing", title="Java")
    with signed_in_client(someone("ravi")) as client:
        found = warm(client, contract(client, 30)["id"])
    assert "Only Meera Staffing" not in [i["firm"] for i in found["items"]]


def counts() -> Any:
    """Rows in every table that queues or keeps mail, tasks or actions."""
    with psycopg.connect(make_conninfo(ADMIN_URL, dbname=TEST_DB)) as conn:
        return conn.execute(
            "SELECT (SELECT count(*) FROM tasks), (SELECT count(*) FROM mail_messages),"
            " (SELECT count(*) FROM action_events), (SELECT count(*) FROM application_events)"
        ).fetchone()


def test_f6_nothing_is_sent(world: World) -> None:
    with signed_in_client(someone("lina")) as client:
        log_rtr(client, vendor="Apex Staffing", title="Java")
        made = contract(client, 30)
        mailer = client.app.state.mailer  # type: ignore[attr-defined]
        mails, rows = len(mailer.sent), counts()
        warm(client, made["id"])
        warm(client, made["id"])
        assert (len(mailer.sent), counts()) == (mails, rows)


def test_f6_the_note_has_the_date_but_no_rate_or_work_status(world: World) -> None:
    with signed_in_client(someone("sam")) as client:
        made = contract(client, 30, rate_amount="85.50", tax_term="w2")
        note = warm(client, made["id"])["note"]
    available = datetime.now(UTC).date() + timedelta(days=31)
    assert f"{available.day} {available:%b %Y}" in note
    assert "$" not in note
    for word in ("85", "rate", "w2", "c2c", "visa", "green card", "citizen", "h-1b", "ead", "opt"):
        assert not re.search(rf"\b{word}\b", note.lower()), word


def test_h7_another_person_gets_404_and_signed_out_gets_401(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(ravi, 30)
        with signed_in_client("meera@example.com") as meera:
            theirs = meera.get(f"/api/v1/contracts/{made['id']}/warm-contacts")
        ravi.cookies.clear()
        nobody = ravi.get(f"/api/v1/contracts/{made['id']}/warm-contacts")
    assert (theirs.status_code, nobody.status_code) == (404, 401)

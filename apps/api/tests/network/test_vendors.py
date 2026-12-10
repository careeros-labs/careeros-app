"""Vendor records: one per vendor name, made by hand or by logging an RTR, with the user's notes,
an avoid flag, and a scorecard counted from the user's own RTRs. Private to the workspace."""

from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

URL = "/api/v1/network/vendors"


def unique(name: str) -> str:
    """Records are never wiped between tests, so each test uses its own names."""
    return f"{name} {uuid7().hex[-8:]}"


def log_rtr(client: TestClient, **fields: Any) -> Any:
    made = client.post("/api/v1/rtr", json=fields, headers={"Idempotency-Key": str(uuid7())})
    assert made.status_code == 201, made.text
    return made.json()


def find(client: TestClient, name: str) -> Any:
    return next(v for v in client.get(URL).json()["items"] if v["name"] == name)


def test_co_ven_07_add_a_vendor_once(world: World) -> None:
    apex = unique("Apex Staffing")
    with signed_in_client("ravi@example.com") as client:
        made = client.post(URL, json={"name": apex, "kind": "prime_vendor", "notes": "Fast payer."})
        again = client.post(URL, json={"name": f"{apex.upper()}, LLC"})
    assert (made.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == made.json()["id"]
    assert again.json()["notes"] == "Fast payer."
    assert made.json()["scorecard"]["rtrs"] == 0


def test_co_ven_07_logging_an_rtr_adds_the_vendor_with_a_scorecard(world: World) -> None:
    apex, bank, shop = unique("Apex Staffing"), unique("Example Bank"), unique("Example Shop")
    with signed_in_client("ravi@example.com") as client:
        log_rtr(
            client,
            vendor=apex,
            end_client=bank,
            title="Data Engineer",
            rate_per_hour="65.00",
            signed_at="2026-11-02T09:00:00Z",
        )
        last = log_rtr(
            client, vendor=apex, end_client=shop, title="QA Engineer", rate_per_hour="72.50"
        )
        log_rtr(client, vendor=apex, title="SRE", signed_at="2026-01-05T09:00:00Z")  # expired now
        vendor = find(client, apex)
        detail = client.get(f"{URL}/{vendor['id']}").json()
    card = vendor["scorecard"]
    assert (card["rtrs"], card["active_rtrs"]) == (3, 2)
    assert card["end_clients"] == [shop, bank]
    assert (card["min_rate_per_hour"], card["max_rate_per_hour"]) == ("65.00", "72.50")
    assert card["last_rtr_at"] == last["signed_at"]
    assert card["first_rtr_at"].startswith("2026-01-05")
    assert [r["vendor"] for r in detail["rtrs"]] == [apex] * 3
    assert detail["rtrs"][0]["id"] == last["id"]


def test_co_ven_07_notes_kind_and_avoid_can_change_and_clear(world: World) -> None:
    name = unique("Blue Vendor")
    with signed_in_client("ravi@example.com") as client:
        made = client.post(
            URL, json={"name": name, "kind": "staffing_agency", "notes": "Pushy."}
        ).json()
        avoided = client.patch(
            f"{URL}/{made['id']}", json={"avoid": True, "avoid_reason": "Asked for a fee."}
        ).json()
        cleared = client.patch(f"{URL}/{made['id']}", json={"kind": None}).json()
        only_avoided = [v["id"] for v in client.get(URL, params={"avoid": True}).json()["items"]]
        renamed = client.patch(f"{URL}/{made['id']}", json={"name": "Other"})
    assert (avoided["avoid"], avoided["avoid_reason"], avoided["notes"]) == (
        True,
        "Asked for a fee.",
        "Pushy.",
    )
    assert (cleared["kind"], cleared["avoid"], cleared["notes"]) == (None, True, "Pushy.")
    assert made["id"] in only_avoided
    assert renamed.status_code == 422  # the name is the vendor; add another vendor instead


def test_h7_another_workspace_cannot_see_or_change_a_vendor(world: World) -> None:
    name = unique("Apex Staffing")
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json={"name": name, "notes": "Ravi's note."}).json()
        log_rtr(ravi, vendor=name, title="Data Engineer")
    with signed_in_client("meera@example.com") as meera:
        names = [v["name"] for v in meera.get(URL).json()["items"]]
        read = meera.get(f"{URL}/{made['id']}")
        change = meera.patch(f"{URL}/{made['id']}", json={"notes": "Taken"})
        mine = meera.post(URL, json={"name": name})
    assert name not in names
    assert (read.status_code, change.status_code) == (404, 404)
    assert mine.status_code == 201
    assert mine.json()["scorecard"]["rtrs"] == 0  # Ravi's RTR never counts for Meera


def test_co_ven_07_writes_need_sign_in_and_the_csrf_token(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        no_csrf = client.post(URL, json={"name": unique("Apex")})
        client.cookies.clear()
        signed_out = client.get(URL)
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert signed_out.status_code == 401


def application_at(client: TestClient, job_id: str, stage: str) -> None:
    made = client.post("/api/v1/applications", json={"job_id": job_id}).json()
    moved = client.patch(
        f"/api/v1/applications/{made['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{made["version"]}"'},
    )
    assert moved.status_code == 200, moved.text


@pytest.mark.anyio
async def test_j5_reply_rate_counts_this_vendors_submissions_that_got_an_answer(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    vendor = unique("Lakeside Talent")
    with signed_in_client("ravi@example.com") as client:
        jobs = [
            j["id"] for j in client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        ]
        for job in jobs:
            log_rtr(
                client, vendor=vendor, title="Java Developer", end_client="Example Bank", job_id=job
            )
        log_rtr(client, vendor=vendor, title="No job linked")
        application_at(client, jobs[0], "screening")  # they answered
        application_at(client, jobs[1], "submitted_by_vendor")  # no answer yet
        # jobs[2] has no application: nothing to count
        card = find(client, vendor)["scorecard"]
    assert (card["rtrs"], card["submissions"], card["replies"]) == (4, 2, 1)
    assert card["reply_rate"]["text"] == "1 of 2"
    assert card["reply_rate"]["rate"] is None  # too few to give a percent

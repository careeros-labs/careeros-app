"""Between an accepted offer and the first approved timesheet: a start checklist the person ticks,
and the 3 vendors who answered most recently, to keep warm. Nothing is ever sent. One switch turns
it all off."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.offers import start_check
from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.settings import Settings
from tests.account.test_account import me
from tests.conftest import DATA_KEY, World
from tests.offers.test_warm_contacts import counts, log_rtr, someone
from tests.platform.test_shared_workspace import team  # noqa: F401  (a fixture)
from tests.support.client import signed_in_client

STEPS = ["background_check", "work_order", "equipment", "start_confirmed"]
SWITCH = "/api/v1/contracts/start-check"


def accept(client: TestClient, **offer: Any) -> Any:
    made = client.post(
        "/api/v1/offers",
        json={"tax_term": "c2c", "rate_amount": "85", "end_client": "Example Bank"} | offer,
    ).json()
    accepted = client.post(
        f"/api/v1/offers/{made['id']}/accept",
        json={},
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert accepted.status_code == 201, accepted.text
    return accepted.json()


def check(client: TestClient, contract_id: str) -> Any:
    got = client.get(f"/api/v1/contracts/{contract_id}/start-check")
    assert got.status_code == 200, got.text
    return got.json()


def tick(client: TestClient, contract_id: str, step: str, on: bool = True) -> Any:
    url = f"/api/v1/contracts/{contract_id}/start-check/{step}"
    done = client.put(url) if on else client.delete(url)
    assert done.status_code == 200, done.text
    return done.json()


def test_n12_shows_from_accept_until_the_first_approved_timesheet(world: World) -> None:
    today = datetime.now(UTC).date()
    with signed_in_client(someone("lina")) as client:
        made = accept(client)
        first = check(client, made["id"])
        sheet = client.post(
            "/api/v1/timesheets",
            json={
                "contract_id": made["id"],
                "week_start": (today - timedelta(days=today.weekday())).isoformat(),
                "hours": "40",
            },
        ).json()
        after_draft = check(client, made["id"])
        url = f"/api/v1/timesheets/{sheet['id']}"
        assert client.patch(url, json={"submitted_on": today.isoformat()}).status_code == 200
        after_submitted = check(client, made["id"])
        assert client.patch(url, json={"approved_on": today.isoformat()}).status_code == 200
        after_approved = check(client, made["id"])
    assert (first["on"], first["active"]) == (True, True)
    assert [s["key"] for s in first["steps"]] == STEPS
    assert all(s["done_at"] is None and not s["quiet"] for s in first["steps"])
    assert all(s["title"] and s["why"] and s["path"].startswith("/") for s in first["steps"])
    assert (after_draft["active"], after_submitted["active"]) == (True, True)
    gone = (after_approved["active"], after_approved["steps"], after_approved["vendors"])
    assert gone == (False, [], [])


def test_n12_an_ended_contract_shows_nothing(world: World) -> None:
    with signed_in_client(someone("arjun")) as client:
        made = accept(client)
        client.patch(f"/api/v1/contracts/{made['id']}", json={"status": "cut_early"})
        found = check(client, made["id"])
    assert (found["active"], found["steps"]) == (False, [])


def test_n12_a_step_can_be_ticked_and_unticked(world: World) -> None:
    with signed_in_client(someone("priya")) as client:
        made = accept(client)
        ticked = tick(client, made["id"], "work_order")
        again = tick(client, made["id"], "work_order")  # a second tick keeps the first time
        unticked = tick(client, made["id"], "work_order", on=False)
        bad = client.put(f"/api/v1/contracts/{made['id']}/start-check/visa")
    done = {s["key"]: s["done_at"] for s in ticked["steps"]}
    assert done["work_order"] is not None
    assert [k for k, v in done.items() if v is None] == [
        "background_check",
        "equipment",
        "start_confirmed",
    ]
    assert {s["key"]: s["done_at"] for s in again["steps"]} == done
    assert all(s["done_at"] is None for s in unticked["steps"])
    assert bad.status_code == 422


def test_n12_a_step_is_quiet_after_5_days_without_a_tick(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    with signed_in_client(someone("sam")) as client:
        made = accept(client)
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=4, hours=23))
        day_4 = check(client, made["id"])
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=5, minutes=1))
        day_5 = check(client, made["id"])
        ticked = tick(client, made["id"], "background_check")  # a tick restarts the 5 days
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=10, minutes=2))
        day_10 = check(client, made["id"])
    assert not any(s["quiet"] for s in day_4["steps"])
    assert all(s["quiet"] for s in day_5["steps"])
    assert not any(s["quiet"] for s in ticked["steps"])
    quiet = {s["key"]: s["quiet"] for s in day_10["steps"]}
    assert quiet == {"background_check": False, "work_order": True, "equipment": True,
                     "start_confirmed": True}  # fmt: skip


def test_n12_the_switch_hides_it_all_and_turns_back_on(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with signed_in_client(someone("meera")) as client:
        log_rtr(client, vendor="Apex Staffing", title="QA")
        made = accept(client)
        monkeypatch.setattr(start_check, "utc_now", lambda: datetime.now(UTC) + timedelta(days=9))
        off = client.put(SWITCH, json={"on": False})
        hidden = check(client, made["id"])
        on = client.put(SWITCH, json={"on": True})
        shown = check(client, made["id"])
    assert (off.status_code, off.json()) == (200, {"on": False})
    assert (hidden["on"], hidden["active"], hidden["steps"], hidden["vendors"]) == (
        False,
        False,
        [],
        [],
    )
    assert (on.json(), shown["on"], shown["active"]) == ({"on": True}, True, True)
    assert all(s["quiet"] for s in shown["steps"])
    assert shown["vendors"]


def test_n12_at_most_3_warm_vendors_newest_first_and_not_this_contracts_own(
    world: World,
) -> None:
    with signed_in_client(someone("ravi")) as client:
        for n, day in enumerate(("2026-01-05", "2026-02-05", "2026-03-05", "2026-04-05")):
            log_rtr(client, vendor=f"Vendor {n}", title="Java", signed_at=f"{day}T09:00:00Z")
        # The vendor of this contract placed you: it is not a backup, so it is not listed.
        log_rtr(client, vendor="Prime Corp", title="Java", signed_at="2026-05-05T09:00:00Z")
        made = accept(client, vendor_chain=["Prime Corp"])
        found = check(client, made["id"])
    assert [v["firm"] for v in found["vendors"]] == ["Vendor 3", "Vendor 2", "Vendor 1"]
    assert {v["caution"] for v in found["vendors"]} == {None}  # never the end client


def test_n12_only_my_own_vendors_and_nothing_is_sent(world: World) -> None:
    with signed_in_client(someone("meera")) as other:
        log_rtr(other, vendor="Only Meera Staffing", title="Java")
    with signed_in_client(someone("lina")) as client:
        made = accept(client)
        mailer = client.app.state.mailer  # type: ignore[attr-defined]
        mails, rows = len(mailer.sent), counts()
        found = check(client, made["id"])
        tick(client, made["id"], "equipment")
        assert (len(mailer.sent), counts()) == (mails, rows)
    assert "Only Meera Staffing" not in [v["firm"] for v in found["vendors"]]


def test_h7_another_person_gets_404_signed_out_401_and_writes_need_csrf(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = accept(ravi)
        url = f"/api/v1/contracts/{made['id']}/start-check"
        with signed_in_client("meera@example.com") as meera:
            theirs = meera.get(url)
            their_tick = meera.put(f"{url}/equipment")
            their_untick = meera.delete(f"{url}/equipment")
        token = ravi.headers.pop("X-CSRF-Token")
        no_csrf = ravi.put(f"{url}/equipment")
        no_csrf_switch = ravi.put(SWITCH, json={"on": False})
        ravi.headers["X-CSRF-Token"] = token
        ravi.cookies.clear()
        nobody = ravi.get(url)
        nobody_switch = ravi.put(SWITCH, json={"on": False})
    assert (theirs.status_code, their_tick.status_code, their_untick.status_code) == (404,) * 3
    codes = {no_csrf.json()["error"]["code"], no_csrf_switch.json()["error"]["code"]}
    assert codes == {"csrf_failed"}
    assert (nobody.status_code, nobody_switch.status_code) == (401, 401)


@pytest.mark.anyio
async def test_n12_the_export_holds_the_ticks_and_the_switch(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        made = accept(client)
        tick(client, made["id"], "start_confirmed")
        client.put(SWITCH, json={"on": False})
        who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
        kek = crypto.load_kek(Settings(data_key=DATA_KEY))
        data = json.loads(await build_export(app_pool, kek, who, datetime.now(UTC)))
        client.put(SWITCH, json={"on": True})
    ours = next(c for c in data["money"]["contracts"] if c["id"] == made["id"])
    assert [s["step"] for s in ours["start_steps"]] == ["start_confirmed"]
    assert data["money"]["start_check_on"] is False


@pytest.mark.anyio
async def test_h7_a_teammate_cannot_read_the_ticks_as_the_app_role(
    app_pool: AsyncConnectionPool,
    team: tuple[str, str],  # noqa: F811
) -> None:
    asha, sam = team
    with signed_in_client(asha) as client:
        made = accept(client)
        tick(client, made["id"], "background_check")
        asha_id, workspace_id = me(client)
    with signed_in_client(sam) as client:
        sam_id, sams_workspace = me(client)
        theirs = client.get(f"/api/v1/contracts/{made['id']}/start-check")
    assert sams_workspace == workspace_id
    assert theirs.status_code == 404
    async with scoped_tx(app_pool, user_id=sam_id, workspace_id=workspace_id) as conn:
        cur = await conn.execute("SELECT count(*) FROM contract_start_steps")
        assert await cur.fetchone() == (0,)
        # Nor write one in Asha's name (a row-level security refusal).
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(
                "INSERT INTO contract_start_steps (workspace_id, user_id, contract_id, step)"
                " VALUES (%s, %s, %s, 'equipment')",
                (workspace_id, asha_id, made["id"]),
            )


@pytest.mark.anyio
async def test_h7_a_teammates_hidden_row_never_blocks_the_owners_tick(
    app_pool: AsyncConnectionPool,
    team: tuple[str, str],  # noqa: F811
) -> None:
    asha, sam = team
    with signed_in_client(asha) as client:
        made = accept(client)
        _, workspace_id = me(client)
        with signed_in_client(sam) as other:
            sam_id, _ = me(other)
        # Sam writes rows on Asha's contract in his own name, straight to the table.
        async with scoped_tx(app_pool, user_id=sam_id, workspace_id=workspace_id) as conn:
            for step in ("equipment", "background_check"):
                await conn.execute(
                    "INSERT INTO contract_start_steps (workspace_id, user_id, contract_id, step)"
                    " VALUES (%s, %s, %s, %s)",
                    (workspace_id, sam_id, made["id"], step),
                )
        ticked = tick(client, made["id"], "equipment")
        unticked = tick(client, made["id"], "equipment", on=False)
    done = {s["key"]: s["done_at"] is not None for s in ticked["steps"]}
    assert done == {"background_check": False, "work_order": False, "equipment": True,
                    "start_confirmed": False}  # fmt: skip
    assert all(s["done_at"] is None for s in unticked["steps"])


def test_n12_it_also_ends_14_days_after_the_start_date(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    today = now.date()
    with signed_in_client(someone("arjun")) as client:
        made = accept(client)
        offer = client.post(
            "/api/v1/offers",
            json={"tax_term": "c2c", "rate_amount": "85", "start_date": None},
        ).json()
        starts = client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={
                "start_date": (today + timedelta(days=10)).isoformat(),
                "end_date": (today + timedelta(days=200)).isoformat(),
            },
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=24))
        day_14 = check(client, starts["id"])  # started 14 days ago: still on
        no_dates = check(client, made["id"])  # no start date: only a timesheet ends it
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=25))
        day_15 = check(client, starts["id"])
    assert (day_14["active"], no_dates["active"]) == (True, True)
    assert (day_15["active"], day_15["steps"], day_15["vendors"]) == (False, [], [])


def test_n12_it_also_ends_when_the_end_date_has_passed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    with signed_in_client(someone("sam")) as client:
        offer = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
        made = client.post(
            f"/api/v1/offers/{offer['id']}/accept",
            json={"end_date": (now.date() + timedelta(days=5)).isoformat()},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=5))
        last_day = check(client, made["id"])
        monkeypatch.setattr(start_check, "utc_now", lambda: now + timedelta(days=6))
        after = check(client, made["id"])
    assert (last_day["active"], after["active"]) == (True, False)


def test_n12_the_ticks_go_with_an_undone_accept(world: World, admin_db: str) -> None:
    with signed_in_client(someone("lina")) as client:
        made = accept(client)
        tick(client, made["id"], "equipment")
        undone = client.post(f"/api/v1/offers/{made['offer_id']}/accept/undo")
    assert undone.status_code == 204, undone.text
    with psycopg.connect(admin_db) as conn:
        left = conn.execute(
            "SELECT count(*) FROM contract_start_steps WHERE contract_id = %s", (made["id"],)
        ).fetchone()
    assert left == (0,)


def test_n12_the_tables_force_rls_with_a_person_only_policy(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        policies = conn.execute(
            "SELECT tablename, policyname, permissive FROM pg_policies"
            " WHERE tablename IN ('contract_start_steps', 'start_check_off') ORDER BY 1, 2"
        ).fetchall()
        forced = conn.execute(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE relname IN ('contract_start_steps', 'start_check_off') ORDER BY 1"
        ).fetchall()
    assert policies == [
        ("contract_start_steps", "contract_start_steps_own", "PERMISSIVE"),
        ("contract_start_steps", "person_only", "RESTRICTIVE"),
        ("start_check_off", "person_only", "RESTRICTIVE"),
        ("start_check_off", "start_check_off_own", "PERMISSIVE"),
    ]
    assert forced == [("contract_start_steps", True, True), ("start_check_off", True, True)]

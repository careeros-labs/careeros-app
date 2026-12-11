"""CO-USR-07: the money clock. A range by default, exact numbers optional, off allowed; sealed,
private to the person, in the export, gone on delete; deadline mode offered from the runway."""

import json
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email
from tests.support.client import signed_in_client

URL = "/api/v1/me/money-clock"
STATUS = "/api/v1/me/status"


def test_co_usr_07_nothing_is_stored_until_the_person_chooses(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL).json()
    assert body["mode"] is None
    assert body["runway_days"] is None


def test_co_usr_07_a_range_needs_the_persons_ok_and_a_choice(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        no_ok = client.put(URL, json={"mode": "range", "range": "1_3", "consent": False})
        no_range = client.put(URL, json={"mode": "range", "consent": True})
    assert no_ok.status_code == 422
    assert no_ok.json()["error"]["code"] == "consent_required"
    assert no_range.status_code == 422


def test_co_usr_07_a_range_is_stored_as_a_bucket_and_counts_the_longest_case(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        saved = client.put(URL, json={"mode": "range", "range": "1_3", "consent": True})
        got = client.get(URL).json()
    assert saved.status_code == 200, saved.text
    assert (got["mode"], got["range"], got["runway_days"]) == ("range", "1_3", 91)
    assert got["note"].startswith("Your estimate")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT runway_mode, runway_bucket, savings_enc FROM money_profile WHERE id = %s",
            (saved.json()["id"],),
        ).fetchone()
    assert row == ("range", "1_3", None)


def test_co_usr_07_exact_numbers_are_sealed_and_give_the_runway(
    world: World, admin_db: str
) -> None:
    exact = {"mode": "exact", "savings": "12000", "monthly_spend": "4000", "consent": True}
    with signed_in_client(fresh_email()) as client:
        saved = client.put(URL, json=exact)
        got = client.get(URL).json()
    assert saved.status_code == 200, saved.text
    assert got["runway_days"] == 91  # 12000 / 4000 * 30.4
    assert (got["savings"], got["monthly_spend"]) == ("12000", "4000")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT savings_enc, monthly_spend_enc, runway_bucket FROM money_profile WHERE id = %s",
            (saved.json()["id"],),
        ).fetchone()
    assert row is not None
    assert b"12000" not in bytes(row[0]) and b"4000" not in bytes(row[1])
    assert row[2] is None


def test_co_usr_07_exact_needs_both_numbers_and_spend_above_zero(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        one = client.put(URL, json={"mode": "exact", "savings": "100", "consent": True})
        zero = client.put(
            URL, json={"mode": "exact", "savings": "100", "monthly_spend": "0", "consent": True}
        )
    assert (one.status_code, zero.status_code) == (422, 422)


def test_co_usr_07_off_keeps_no_numbers_and_needs_no_ok(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        exact = {"mode": "exact", "savings": "5000", "monthly_spend": "2500", "consent": True}
        client.put(URL, json=exact)
        off = client.put(URL, json={"mode": "off", "consent": False})
        got = client.get(URL).json()
    assert off.status_code == 200, off.text
    assert (got["mode"], got["runway_days"], got["savings"]) == ("off", None, None)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT savings_enc, monthly_spend_enc, runway_bucket FROM money_profile WHERE id = %s",
            (off.json()["id"],),
        ).fetchone()
    assert row == (None, None, None)


def test_co_usr_07_nobody_else_sees_the_row(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "range", "range": "lt1", "consent": True})
    with signed_in_client(fresh_email()) as other:
        assert other.get(URL).json()["mode"] is None
        assert other.delete(URL).status_code == 404


def test_co_usr_07_the_requests_need_a_sign_in(world: World) -> None:
    from fastapi.testclient import TestClient

    from careeros_api.main import create_app

    with TestClient(create_app()) as anon:
        assert anon.get(URL).status_code == 401


def test_co_usr_07_delete_removes_it(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        saved = client.put(URL, json={"mode": "range", "range": "3_6", "consent": True})
        gone = client.delete(URL)
        after = client.get(URL).json()
    assert (gone.status_code, after["mode"]) == (204, None)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        left = conn.execute(
            "SELECT count(*) FROM money_profile WHERE id = %s", (saved.json()["id"],)
        ).fetchone()
    assert left == (0,)


@pytest.mark.anyio
async def test_co_usr_07_export_holds_the_money_clock_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        exact = {"mode": "exact", "savings": "9000", "monthly_spend": "3000", "consent": True}
        assert client.put(URL, json=exact).status_code == 200
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert (data["money_clock"]["savings"], data["money_clock"]["runway_days"]) == ("9000", 91)


def test_co_usr_07_deadline_mode_is_offered_from_a_short_runway(world: World) -> None:
    short = {"mode": "exact", "savings": "6000", "monthly_spend": "3000", "consent": True}
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "range", "range": "6_plus", "consent": True})
        calm = client.get(STATUS).json()["deadline_offer"]
        client.put(URL, json=short)  # 6000 / 3000 * 30.4 = 60 days
        offer = client.get(STATUS).json()["deadline_offer"]
    assert calm is None
    assert (offer["label"], offer["days_left"], offer["typical_days"]) == (
        "Money runway (your estimate)",
        60,
        102,
    )

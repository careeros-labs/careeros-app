"""CO-USR-07: the money clock. A range by default, exact numbers optional, off allowed; sealed,
private, in the export, gone with the account; deadline mode offered from the runway."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email
from tests.support.client import signed_in_client

URL = "/api/v1/me/money-clock"


def rows(admin_db: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        return conn.execute(
            "SELECT runway_mode, range_bucket, savings_enc, monthly_spend_enc FROM money_profile"
        ).fetchall()


def test_co_usr_07_default_is_a_range_with_nothing_stored(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        got = client.get(URL).json()
    assert (got["mode"], got["range"], got["runway_months"]) == ("range", None, None)
    assert got["deadline_offer"] is False
    assert got["note"].startswith("Your estimate")


def test_co_usr_07_a_range_is_stored_as_a_bucket(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        saved = client.put(URL, json={"mode": "range", "range": "1to3"})
        got = client.get(URL).json()
    assert saved.status_code == 200, saved.text
    assert (got["mode"], got["range"], got["deadline_offer"]) == ("range", "1to3", True)
    assert ("range", "1to3", None, None) in rows(admin_db)


def test_co_usr_07_exact_is_sealed_and_gives_months(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "exact", "savings": 12000, "monthly_spend": 4000})
        got = client.get(URL).json()
    assert (got["savings"], got["monthly_spend"], got["runway_months"]) == (12000, 4000, 3.0)
    sealed = [r for r in rows(admin_db) if r[0] == "exact" and r[2] and r[3]]
    assert sealed
    assert all(b"12000" not in bytes(r[2]) for r in sealed)


def test_co_usr_07_exact_needs_both_numbers_and_spend_above_zero(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        one = client.put(URL, json={"mode": "exact", "savings": 100})
        zero = client.put(URL, json={"mode": "exact", "savings": 100, "monthly_spend": 0})
        no_range = client.put(URL, json={"mode": "range"})
    assert (one.status_code, zero.status_code, no_range.status_code) == (422, 422, 422)


def test_co_usr_07_off_clears_the_numbers(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "exact", "savings": 5000, "monthly_spend": 2500})
        off = client.put(URL, json={"mode": "off"})
        got = client.get(URL).json()
    assert off.status_code == 200, off.text
    assert (got["mode"], got["savings"], got["runway_months"], got["deadline_offer"]) == (
        "off",
        None,
        None,
        False,
    )
    assert ("off", None, None, None) in rows(admin_db)


def test_co_usr_07_nobody_else_sees_the_row(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "range", "range": "lt1"})
    with signed_in_client(fresh_email()) as other:
        got = other.get(URL).json()
    assert (got["mode"], got["range"]) == ("range", None)


def test_co_usr_07_a_write_needs_the_csrf_token(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.headers.pop("X-CSRF-Token")
        assert client.put(URL, json={"mode": "off"}).status_code == 403


def test_co_usr_07_signed_out_is_401(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401
        assert client.put(URL, json={"mode": "off"}).status_code == 401


def test_co_usr_07_a_long_runway_offers_nothing(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "exact", "savings": 60000, "monthly_spend": 3000})
        got = client.get(URL).json()
    assert (got["runway_months"], got["deadline_offer"]) == (20.0, False)


@pytest.mark.anyio
async def test_co_usr_07_export_holds_it_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        assert (
            client.put(
                URL, json={"mode": "exact", "savings": 9000, "monthly_spend": 3000}
            ).status_code
            == 200
        )
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert (data["money_clock"]["savings"], data["money_clock"]["runway_months"]) == (9000, 3.0)


@pytest.mark.anyio
async def test_co_usr_07_the_app_role_cannot_read_or_change_another_persons_row(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        assert client.put(URL, json={"mode": "range", "range": "lt1"}).status_code == 200
    async with scoped_tx(
        app_pool, user_id=world.meera.user_id, workspace_id=world.meera.workspace_id
    ) as conn:
        seen = await conn.execute(
            "SELECT count(*) FROM money_profile WHERE user_id = %s", (world.ravi.user_id,)
        )
        changed = await conn.execute(
            "UPDATE money_profile SET runway_mode = 'off' WHERE user_id = %s",
            (world.ravi.user_id,),
        )
        assert await seen.fetchone() == (0,)
        assert changed.rowcount == 0


def test_co_usr_07_a_short_legal_clock_offers_deadline_mode_even_with_money_off(
    world: World,
) -> None:
    soon = (datetime.now(UTC) + timedelta(days=40)).date().isoformat()
    with signed_in_client(fresh_email()) as client:
        client.put("/api/v1/me/status/ead_end", json={"ends_on": soon, "consent": True})
        client.put(URL, json={"mode": "range", "range": "6plus"})
        long_money = client.get(URL).json()
        client.put(URL, json={"mode": "off"})
        off = client.get(URL).json()
        client.put(URL, json={"mode": "range", "range": "1to3"})
        both = client.get(URL).json()
    assert (long_money["deadline_offer"], long_money["deadline_reason"]) == (True, "legal")
    assert (off["deadline_offer"], off["deadline_reason"]) == (True, "legal")
    assert both["deadline_reason"] == "legal"


def test_co_usr_07_the_reason_is_money_or_nothing_without_a_legal_clock(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(URL, json={"mode": "range", "range": "1to3"})
        short = client.get(URL).json()
        client.put(URL, json={"mode": "range", "range": "6plus"})
        long = client.get(URL).json()
    assert (short["deadline_offer"], short["deadline_reason"]) == (True, "money")
    assert (long["deadline_offer"], long["deadline_reason"]) == (False, None)

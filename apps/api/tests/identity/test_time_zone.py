"""A person saves their own time zone on /me, so "today" can mean their today. All fictional."""

from collections.abc import Iterator
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

ME = "/api/v1/me"


@pytest.fixture
def newcomer(world: World) -> Iterator[TestClient]:
    with signed_in_client(f"zone-{uuid7().hex[-10:]}@example.com") as client:
        yield client


def refused_field(response: Any) -> list[object]:
    body = response.json()
    assert response.status_code == 422, body
    assert body["error"]["code"] == "validation_failed"
    return [f["loc"][-1] for f in body["error"]["details"]["fields"]]


def test_co_adm_01_me_has_no_time_zone_until_one_is_saved(newcomer: TestClient) -> None:
    assert newcomer.get(ME).json()["timezone"] is None
    saved = newcomer.patch(ME, json={"timezone": "America/Chicago"})
    assert saved.status_code == 200
    assert saved.json()["timezone"] == "America/Chicago"
    assert newcomer.get(ME).json()["timezone"] == "America/Chicago"


@pytest.mark.parametrize("zone", ["America/Chicago", "Asia/Kolkata", "Europe/London"])
def test_co_adm_01_real_time_zones_are_saved(newcomer: TestClient, zone: str) -> None:
    assert newcomer.patch(ME, json={"timezone": zone}).json()["timezone"] == zone
    assert newcomer.get(ME).json()["timezone"] == zone


@pytest.mark.parametrize(
    "zone",
    [
        "UTC+5",
        "CST",
        "",
        "Mars/Olympus",
        "A" * 65,
        "../etc/passwd",
        "america/chicago",
        "AMERICA/CHICAGO",
        "posixrules",
    ],
)
def test_co_adm_01_made_up_time_zones_are_refused(newcomer: TestClient, zone: str) -> None:
    newcomer.patch(ME, json={"timezone": "Asia/Kolkata"})
    assert refused_field(newcomer.patch(ME, json={"timezone": zone})) == ["timezone"]
    assert newcomer.get(ME).json()["timezone"] == "Asia/Kolkata"


def test_co_adm_01_other_fields_are_refused(newcomer: TestClient) -> None:
    assert "role" in refused_field(newcomer.patch(ME, json={"role": "admin"}))
    # One PATCH /me for time zone, locale and currency: each may be left out, but not all three.
    assert refused_field(newcomer.patch(ME, json={})) == ["body"]


def test_co_adm_01_null_clears_the_time_zone(newcomer: TestClient) -> None:
    newcomer.patch(ME, json={"timezone": "Europe/London"})
    assert newcomer.patch(ME, json={"timezone": None}).json()["timezone"] is None
    assert newcomer.get(ME).json()["timezone"] is None


def test_co_adm_01_saving_the_time_zone_needs_csrf(newcomer: TestClient) -> None:
    refused = newcomer.patch(ME, json={"timezone": "Asia/Kolkata"}, headers={"X-CSRF-Token": ""})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "csrf_failed"
    assert newcomer.get(ME).json()["timezone"] is None


def test_co_adm_01_saving_the_time_zone_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.post("/auth/logout")
        assert client.patch(ME, json={"timezone": "Asia/Kolkata"}).status_code == 401


def test_co_adm_01_saving_changes_only_your_own_row(world: World, admin_db: str) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE users SET time_zone = 'Europe/London' WHERE id = %s", (world.meera.user_id,)
        )
    with signed_in_client("ravi@example.com") as ravi:
        assert ravi.patch(ME, json={"timezone": "Asia/Kolkata"}).status_code == 200
        ravi.patch(ME, json={"timezone": None})
    with signed_in_client("meera@example.com") as meera:
        assert meera.get(ME).json()["timezone"] == "Europe/London"
        meera.patch(ME, json={"timezone": None})


@pytest.mark.anyio
async def test_co_adm_01_app_role_cannot_change_another_persons_time_zone(
    app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    ravi, meera = world.ravi, world.meera
    async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
        cur = await c.execute(
            "UPDATE users SET time_zone = 'Asia/Kolkata' WHERE id = %s", (ravi.user_id,)
        )
        assert cur.rowcount == 0
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT time_zone FROM users WHERE id = %s", (ravi.user_id,))
        assert row.fetchone() == (None,)
    with psycopg.connect(admin_db) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE users SET time_zone = %s WHERE id = %s", ("A" * 65, ravi.user_id))

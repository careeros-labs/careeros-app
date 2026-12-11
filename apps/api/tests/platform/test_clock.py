"""A person's "today" is the date on their own clock, not in London. Everyone is fictional."""

import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform import clock
from careeros_api.platform.clock import accepted_zones, local_today, person_zone
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

LATE_ON_DEC_9 = datetime(2026, 12, 9, 23, 30, tzinfo=UTC)


def test_co_adm_01_local_today_across_the_date_line() -> None:
    assert local_today(ZoneInfo("Asia/Kolkata"), LATE_ON_DEC_9) == date(2026, 12, 10)
    assert local_today(ZoneInfo("America/Chicago"), LATE_ON_DEC_9) == date(2026, 12, 9)
    assert local_today(ZoneInfo("UTC"), LATE_ON_DEC_9) == date(2026, 12, 9)
    assert local_today(ZoneInfo("Pacific/Kiritimati"), datetime(2026, 12, 9, 10, tzinfo=UTC)) == (
        date(2026, 12, 10)
    )


def test_co_adm_01_local_today_on_daylight_saving_change_days() -> None:
    chicago = ZoneInfo("America/Chicago")
    # 8 Mar 2026: clocks go forward at 2 am, so Chicago is UTC-5 from then on.
    assert local_today(chicago, datetime(2026, 3, 9, 4, 59, tzinfo=UTC)) == date(2026, 3, 8)
    assert local_today(chicago, datetime(2026, 3, 9, 5, 0, tzinfo=UTC)) == date(2026, 3, 9)
    # 1 Nov 2026: clocks go back at 2 am, so Chicago is UTC-6 again.
    assert local_today(chicago, datetime(2026, 11, 2, 5, 59, tzinfo=UTC)) == date(2026, 11, 1)
    assert local_today(chicago, datetime(2026, 11, 2, 6, 0, tzinfo=UTC)) == date(2026, 11, 2)


def test_co_adm_01_local_today_needs_a_time_with_its_offset() -> None:
    with pytest.raises(ValueError, match="offset"):
        local_today(ZoneInfo("Asia/Kolkata"), datetime(2026, 12, 9, 23, 30))


@pytest.mark.anyio
async def test_co_adm_01_person_zone_falls_back_to_utc_then_reads_the_saved_zone(
    app_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    meera = world.meera
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET time_zone = NULL WHERE id = %s", (meera.user_id,))
    async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
        assert await person_zone(c, meera.user_id) == ZoneInfo("UTC")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET time_zone = 'Asia/Kolkata' WHERE id = %s", (meera.user_id,))
    try:
        async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
            assert await person_zone(c, meera.user_id) == ZoneInfo("Asia/Kolkata")
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE users SET time_zone = NULL WHERE id = %s", (meera.user_id,))


@pytest.mark.anyio
async def test_co_adm_01_sql_today_matches_python_today(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
        cur = await c.execute(
            "SELECT (%s::timestamptz AT TIME ZONE %s)::date", (LATE_ON_DEC_9, "Asia/Kolkata")
        )
        assert await cur.fetchone() == (date(2026, 12, 10),)


@pytest.mark.anyio
async def test_co_adm_01_person_zone_with_a_bad_stored_name_falls_back_to_utc(
    app_pool: AsyncConnectionPool, world: World, admin_db: str, caplog: pytest.LogCaptureFixture
) -> None:
    meera = world.meera
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET time_zone = 'Mars/Olympus' WHERE id = %s", (meera.user_id,))
    try:
        async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
            with caplog.at_level(logging.WARNING):
                assert await person_zone(c, meera.user_id) == ZoneInfo("UTC")
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE users SET time_zone = NULL WHERE id = %s", (meera.user_id,))
    assert "Mars" not in caplog.text
    assert [r.msg for r in caplog.records] == ["clock.unknown_time_zone"]


@pytest.mark.anyio
async def test_co_adm_01_postgres_knows_every_accepted_zone(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
        cur = await c.execute(
            "SELECT z FROM unnest(%s::text[]) AS z"
            " WHERE NOT EXISTS (SELECT 1 FROM pg_timezone_names p WHERE p.name = z)",
            (sorted(accepted_zones()),),
        )
        assert await cur.fetchall() == []
    assert {"America/Chicago", "Asia/Kolkata", "UTC"} <= accepted_zones()
    assert "posixrules" not in accepted_zones()


def test_co_adm_01_old_alias_names_are_not_accepted() -> None:
    """Some Postgres builds lack the old alias names, so only the real place names are offered;
    one saved before this rule falls back to UTC (person_zone) instead of breaking a page."""
    assert not {"Africa/Asmera", "America/Fort_Wayne", "US/Central"} & accepted_zones()
    assert {"Africa/Asmara", "America/Indiana/Indianapolis", "Europe/Amsterdam"} <= accepted_zones()


def test_co_adm_01_without_a_system_zone_tab_the_tzdata_package_tab_is_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slim image has no zone.tab on disk, only the tzdata pip package: aliases stay refused."""
    pkg = tmp_path / "tzdata" / "zoneinfo"
    pkg.mkdir(parents=True)
    (tmp_path / "tzdata" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    rows = ["Africa/Asmara", "America/Chicago", "America/Indiana/Indianapolis", "Europe/Amsterdam"]
    (pkg / "zone.tab").write_text("# fake\n" + "".join(f"XX\t+0000+00000\t{z}\n" for z in rows))
    monkeypatch.setattr(clock, "TZPATH", ())
    monkeypatch.syspath_prepend(str(tmp_path))
    accepted_zones.cache_clear()
    try:
        zones = accepted_zones()
    finally:
        for name in ("tzdata", "tzdata.zoneinfo"):
            sys.modules.pop(name, None)
        accepted_zones.cache_clear()
    assert zones == {*rows, "UTC"}
    assert not {"Africa/Asmera", "America/Fort_Wayne"} & zones


def _no_zone_events(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.msg == "clock.no_time_zone_data"]


def test_co_adm_01_startup_says_once_when_the_server_has_no_time_zone_data(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(clock, "accepted_zones", frozenset)
    with caplog.at_level(logging.ERROR), signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/me").status_code == 200
    assert [r.levelno for r in _no_zone_events(caplog)] == [logging.ERROR]


def test_co_adm_01_startup_is_quiet_when_time_zone_data_is_there(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR), signed_in_client("ravi@example.com"):
        pass
    assert _no_zone_events(caplog) == []

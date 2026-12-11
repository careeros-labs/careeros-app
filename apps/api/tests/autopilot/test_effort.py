"""NFR-12: the person's own time in CareerOS (book product/requirements.md NFR-12, map row S46/S47
"About 4 min today · 31 min this week"). The page counts one active minute at most once a minute;
more than 20 minutes a day on 5 of the last 7 days suggests fewer lanes and cards.
Fictional people and fixed dates only."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.autopilot.effort import effort, record
from careeros_api.identity import Principal
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/autopilot/effort"
DAY = datetime(2026, 3, 9, 15, 0, tzinfo=UTC)  # a Monday long past: no other test writes it


@pytest.mark.anyio
async def test_nfr_12_counts_each_minute_once_and_suggests_fewer_after_5_long_days(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    who = Principal(world.meera.user_id, world.meera.workspace_id, b"")
    for second in (0, 10, 59):  # three pings in one minute are one minute
        await record(app_pool, who, DAY + timedelta(seconds=second))
    for minute in range(1, 4):
        await record(app_pool, who, DAY + timedelta(minutes=minute))
    today = await effort(app_pool, who, DAY + timedelta(minutes=5))
    assert (today.today_minutes, today.week_minutes, today.suggest_fewer) == (4, 4, False)

    for back in range(1, 5):  # 4 more long days (21 minutes each) before it
        for minute in range(21):
            await record(app_pool, who, DAY - timedelta(days=back, minutes=minute))
    four = await effort(app_pool, who, DAY + timedelta(minutes=5))
    assert (four.week_minutes, four.long_days, four.suggest_fewer) == (4 + 84, 4, False)
    for minute in range(17, 21):  # today becomes the 5th long day
        await record(app_pool, who, DAY + timedelta(minutes=minute))
    five = await effort(app_pool, who, DAY + timedelta(minutes=30))
    assert (five.today_minutes, five.long_days, five.suggest_fewer) == (8, 4, False)
    for minute in range(21, 34):
        await record(app_pool, who, DAY + timedelta(minutes=minute))
    assert (await effort(app_pool, who, DAY + timedelta(minutes=40))).suggest_fewer is True
    # 8 days later the old days are out of the week.
    later = await effort(app_pool, who, DAY + timedelta(days=8))
    assert (later.today_minutes, later.week_minutes, later.suggest_fewer) == (0, 0, False)


@pytest.mark.anyio
async def test_nfr_12_the_day_is_the_persons_own_day(
    app_pool: AsyncConnectionPool, admin_db: str
) -> None:
    """18:30 and 23:45 in Chicago are on two UTC days but one Chicago day."""
    email = fresh_email()
    with signed_in_client(email) as client:
        client.post(f"{URL}/minute")
        assert client.post(f"{URL}/minute").status_code == 204
        body = client.get(URL).json()
    assert (body["today_minutes"], body["goal_minutes"]) == (1, 10)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET time_zone = 'America/Chicago' WHERE email = %s", (email,))
        row = conn.execute(
            "SELECT u.id, m.workspace_id FROM users u JOIN memberships m ON m.user_id = u.id"
            " WHERE u.email = %s",
            (email,),
        ).fetchone()
    assert row is not None
    who = Principal(row[0], row[1], b"")
    await record(app_pool, who, datetime(2026, 3, 9, 23, 30, tzinfo=UTC))  # 18:30 on 9 March
    late = datetime(2026, 3, 10, 4, 45, tzinfo=UTC)  # 23:45 on 9 March in Chicago (CDT)
    assert (await effort(app_pool, who, late)).today_minutes == 1

    # A saved name this server's zone data lacks reads as UTC days, not a 500 (review of 7809a40e).
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET time_zone = 'US/Pacific-New' WHERE email = %s", (email,))
    assert (await effort(app_pool, who, late)).today_minutes == 0  # 23:30 UTC was 9 March


def test_nfr_12_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401
        assert client.post(f"{URL}/minute").status_code in (401, 403)

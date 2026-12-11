"""NFR-12: how much of the person's day CareerOS takes (book product/requirements.md NFR-12).
The page sends one ping a minute while the person is active on it; each minute counts once. The
goal is 10 minutes a day; more than 20 minutes on 5 of the last 7 days suggests fewer lanes and
cards. Days are the person's own (the time zone saved in Settings), else UTC days."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg_pool import AsyncConnectionPool

from careeros_api.autopilot.schemas import AutopilotEffortOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

GOAL_MINUTES = 10
LONG_DAY_MINUTES = 20
LONG_DAYS_TO_SUGGEST = 5
WEEK_DAYS = 7


async def record(pool: AsyncConnectionPool, who: Principal, now: datetime) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await conn.execute(
            "INSERT INTO active_minutes (workspace_id, user_id, minute)"
            " VALUES (%s, %s, date_trunc('minute', %s::timestamptz))"
            " ON CONFLICT DO NOTHING",
            (who.workspace_id, who.user_id, now),
        )


async def effort(pool: AsyncConnectionPool, who: Principal, now: datetime) -> AutopilotEffortOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute("SELECT time_zone FROM users WHERE id = %s", (who.user_id,))
        row = await cur.fetchone()
        zone = row[0] if row and row[0] else "UTC"
        today = now.astimezone(ZoneInfo(zone)).date()
        cur = await conn.execute(
            "SELECT (minute AT TIME ZONE %s)::date, count(*) FROM active_minutes"
            " WHERE workspace_id = %s AND user_id = %s AND minute >= %s AND minute <= %s"
            " GROUP BY 1",
            (zone, who.workspace_id, who.user_id, now - timedelta(days=WEEK_DAYS + 1), now),
        )
        per_day = {day: count for day, count in await cur.fetchall()}
    week = [per_day.get(today - timedelta(days=back), 0) for back in range(WEEK_DAYS)]
    long_days = sum(1 for minutes in week if minutes > LONG_DAY_MINUTES)
    return AutopilotEffortOut(
        today_minutes=week[0],
        week_minutes=sum(week),
        long_days=long_days,
        suggest_fewer=long_days >= LONG_DAYS_TO_SUGGEST,
        goal_minutes=GOAL_MINUTES,
    )


async def export_minutes(pool: AsyncConnectionPool, who: Principal) -> list[datetime]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT minute FROM active_minutes WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY minute",
            (who.workspace_id, who.user_id),
        )
        return [minute for (minute,) in await cur.fetchall()]

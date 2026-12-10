"""Times a person can take calls, and the next ones to offer in a scheduling reply."""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg_pool import AsyncConnectionPool

from careeros_api.availability import repo
from careeros_api.availability.schemas import Availability, DatedWindow, WeeklyWindow
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

# How far ahead a scheduling reply looks for windows.
LOOK_AHEAD = timedelta(days=14)


def next_slots(
    availability: Availability, now: datetime, count: int
) -> list[tuple[datetime, datetime]]:
    """The next `count` windows that start after `now`, soonest first, as start and end in the
    person's zone. Interview-scheduling reply drafts offer only these; an empty list means the
    reply must stay a draft for the person to finish."""
    zone = ZoneInfo(availability.time_zone)
    first = now.astimezone(zone).date()
    found = set()
    for n in range(LOOK_AHEAD.days + 1):
        day = first + timedelta(days=n)
        for hours in _windows_on(availability, day):
            starts = datetime.combine(day, hours.starts, zone)
            if starts > now:
                found.add((starts, datetime.combine(day, hours.ends, zone)))
    return sorted(found)[:count]


def _windows_on(availability: Availability, day: date) -> list[WeeklyWindow | DatedWindow]:
    weekly = [w for w in availability.weekly if w.weekday == day.weekday()]
    return [*weekly, *(w for w in availability.dates if w.on == day)]


async def get_availability(pool: AsyncConnectionPool, who: Principal) -> Availability:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.windows(conn, who.workspace_id, who.user_id)
    if not rows:
        return Availability()
    return Availability(
        time_zone=rows[0]["time_zone"],
        weekly=[
            WeeklyWindow(weekday=row["weekday"], starts=row["starts"], ends=row["ends"])
            for row in rows
            if row["on_date"] is None
        ],
        dates=[
            DatedWindow(on=row["on_date"], starts=row["starts"], ends=row["ends"])
            for row in rows
            if row["on_date"] is not None
        ],
    )


async def put_availability(
    pool: AsyncConnectionPool, who: Principal, body: Availability
) -> Availability:
    rows = [
        {"weekday": w.weekday, "on_date": None, "starts": w.starts, "ends": w.ends}
        for w in body.weekly
    ] + [{"weekday": None, "on_date": w.on, "starts": w.starts, "ends": w.ends} for w in body.dates]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.replace(
            conn, who.workspace_id, who.user_id, [r | {"time_zone": body.time_zone} for r in rows]
        )
    return await get_availability(pool, who)


async def export_availability(pool: AsyncConnectionPool, who: Principal) -> dict[str, Any]:
    return (await get_availability(pool, who)).model_dump(mode="json")

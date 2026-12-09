"""Whose "today": a person's day starts at midnight on their own clock, not in UTC.

In Python: `local_today(await person_zone(conn, user_id), now)`.
In SQL: pass the zone name as a parameter, `(now() AT TIME ZONE %s)::date` with `zone.key`.
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from psycopg import AsyncConnection
from pydantic import AfterValidator, StringConstraints


def _zone(name: str) -> str:
    """An IANA time zone name such as America/Chicago."""
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:  # ValueError: a path such as ../../etc/passwd
        raise ValueError("not a known time zone, e.g. America/Chicago") from None
    return name


TimeZone = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=64), AfterValidator(_zone)
]


async def person_zone(conn: AsyncConnection, user_id: UUID) -> ZoneInfo:
    """The person's saved time zone; UTC when they have not set one (or the row is not visible)."""
    cur = await conn.execute("SELECT time_zone FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    return ZoneInfo(row[0]) if row and row[0] else ZoneInfo("UTC")


def local_today(zone: ZoneInfo, now: datetime) -> date:
    """The date on the person's clock at `now`, e.g. 23:30 UTC on 9 Dec is 10 Dec in Kolkata."""
    if now.tzinfo is None:
        raise ValueError("now needs its UTC offset")
    return now.astimezone(zone).date()

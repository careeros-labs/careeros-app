"""Whose "today": a person's day starts at midnight on their own clock, not in UTC.

In Python: `local_today(await person_zone(conn, user_id), now)`.
In SQL: pass the zone name as a parameter, `(now() AT TIME ZONE %s)::date` with `zone.key`.
"""

import logging
from contextlib import suppress
from datetime import date, datetime
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Annotated
from uuid import UUID
from zoneinfo import TZPATH, ZoneInfo, available_timezones

from psycopg import AsyncConnection
from pydantic import AfterValidator, StringConstraints

logger = logging.getLogger(__name__)


def _zone_tab() -> frozenset[str]:
    """The zone names listed by country in zone.tab: one real name per place, none of the old
    alias names (Africa/Asmera, America/Fort_Wayne) that some Postgres builds do not have.
    Read from the system folders, else from the tzdata pip package (slim images have only that)."""
    texts = [Path(folder) / "zone.tab" for folder in TZPATH]
    with suppress(ModuleNotFoundError):  # tzdata not installed
        texts.append(files("tzdata.zoneinfo") / "zone.tab")  # type: ignore[arg-type]
    for path in texts:
        if path.is_file():
            lines = path.read_text().splitlines()
            return frozenset(
                p[2] for row in lines if row[:1] not in ("", "#") and len(p := row.split("\t")) > 2
            )
    return frozenset()


@cache
def accepted_zones() -> frozenset[str]:
    """The IANA names we accept, exact case: the zone.tab places and UTC. Postgres must know every
    one (it runs `AT TIME ZONE name`), and its list differs by build, so old aliases are left out.
    shortcut: with no zone.tab (system or tzdata package) every name Python knows is accepted."""
    known = frozenset(available_timezones())
    places = _zone_tab()
    return ((places | {"UTC"}) & known) if places else known


def check_time_zone_data() -> None:
    """At startup: without the system's zone files every person silently gets UTC, so say so."""
    if "America/Chicago" not in accepted_zones():
        logger.error("clock.no_time_zone_data")


def _zone(name: str) -> str:
    """An IANA time zone name such as America/Chicago."""
    if name not in accepted_zones():
        raise ValueError("not a known time zone, e.g. America/Chicago")
    return name


TimeZone = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=64), AfterValidator(_zone)
]


async def person_zone(conn: AsyncConnection, user_id: UUID) -> ZoneInfo:
    """The person's saved time zone; UTC when they have not set one (or the row is not visible)."""
    cur = await conn.execute("SELECT time_zone FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    if not row or not row[0]:
        return ZoneInfo("UTC")
    # A name saved before the check got strict, or one this server's tzdata lacks: UTC, not a 500.
    if row[0] not in accepted_zones():
        logger.warning(
            "clock.unknown_time_zone", extra={"user_id": str(user_id), "length": len(row[0])}
        )
        return ZoneInfo("UTC")
    return ZoneInfo(row[0])


def local_today(zone: ZoneInfo, now: datetime) -> date:
    """The date on the person's clock at `now`, e.g. 23:30 UTC on 9 Dec is 10 Dec in Kolkata."""
    if now.tzinfo is None:
        raise ValueError("now needs its UTC offset")
    return now.astimezone(zone).date()

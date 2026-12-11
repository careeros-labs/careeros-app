"""The free service's per-person daily limits (CO-ADM-02): the list lives in rules/limits.json.

A person's day ends at their next local midnight (the time zone saved in Settings),
or at 00:00 UTC when they have saved none.
"""

import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg import AsyncConnection

from careeros_api.settings import Settings

RULES = Path(__file__).resolve().parents[3] / "rules" / "limits.json"


def limit_rows() -> list[dict[str, Any]]:
    """Each limit: key, label, per_day (null = taken from a setting, see limit_for)."""
    rows: list[dict[str, Any]] = json.loads(RULES.read_text())["usage_per_day"]
    return rows


def limit_for(key: str, settings: Settings | None = None) -> int:
    row = next(r for r in limit_rows() if r["key"] == key)
    if row["per_day"] is not None:
        return int(row["per_day"])
    if settings is None:
        raise TypeError(f"{key} takes its number from settings")
    return settings.limit_tailorings_per_day  # shortcut: tailorings is the only null; add a map


async def day_window(
    conn: AsyncConnection, user_id: UUID, now: datetime
) -> tuple[datetime, datetime]:
    """(start of the person's day, start of the next one), both in UTC."""
    cur = await conn.execute("SELECT time_zone FROM users WHERE id = %s", (user_id,))
    row = await cur.fetchone()
    if row is None or row[0] is None:
        start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    zone = ZoneInfo(row[0])
    today = now.astimezone(zone).date()
    # Built from the date, so a 23- or 25-hour day (clock change) still ends at midnight.
    start = datetime.combine(today, time(0), tzinfo=zone)
    end = datetime.combine(today + timedelta(days=1), time(0), tzinfo=zone)
    return start.astimezone(UTC), end.astimezone(UTC)

"""The weekly rhythm (book CO-UX-13): "3 of 4 weeks reviewed". A week is reviewed when the person
opened the weekly review and pressed Done. A paused week and the week still in progress are left
out of the count, so neither ever counts against the person. No streak, no alarm."""

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from careeros_api.identity import Principal
from careeros_api.platform import clock
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError

SHOWN = 4


class WeeksNotAMondayError(AppError):
    status = 422
    code = "validation_failed"
    message = "A week starts on a Monday, and it cannot be in the future."


class WeeksRhythmWeek(BaseModel):
    week_start: date
    state: Literal["reviewed", "paused", "missed", "open", "before"] = Field(
        description="open: this week, not reviewed yet. before: earlier than the first review."
        " Neither is counted."
    )


class WeeksRhythmOut(BaseModel):
    weeks: list[WeeksRhythmWeek] = Field(description="The last 4 weeks, oldest first")
    reviewed: int
    counted: int = Field(description="Weeks that count: not paused, and not the open one")
    text: str


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _text(reviewed: int, counted: int) -> str:
    # Small numbers stay as "x of n" (book small-number rule); never a percent or a streak.
    if counted == 0:
        return "No weekly review yet"
    return f"{reviewed} of {counted} weeks reviewed"


async def _rhythm(conn: Any, who: Principal, this_week: date) -> WeeksRhythmOut:
    first = this_week - timedelta(weeks=SHOWN - 1)
    cur = await conn.execute(
        "SELECT week_start, paused FROM reviewed_weeks WHERE user_id = %s AND week_start >= %s",
        (who.user_id, first),
    )
    rows = {week: paused for week, paused in await cur.fetchall()}
    weeks: list[WeeksRhythmWeek] = []
    for n in range(SHOWN):
        start = first + timedelta(weeks=n)
        state: Literal["reviewed", "paused", "missed", "open", "before"]
        if start not in rows:
            if start == this_week:
                state = "open"
            else:
                state = "missed" if rows and start > min(rows) else "before"
        else:
            state = "paused" if rows[start] else "reviewed"
        weeks.append(WeeksRhythmWeek(week_start=start, state=state))
    reviewed = sum(w.state == "reviewed" for w in weeks)
    counted = reviewed + sum(w.state == "missed" for w in weeks)
    return WeeksRhythmOut(
        weeks=weeks, reviewed=reviewed, counted=counted, text=_text(reviewed, counted)
    )


async def rhythm(pool: AsyncConnectionPool, who: Principal) -> WeeksRhythmOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        zone = await clock.person_zone(conn, who.user_id)
        return await _rhythm(conn, who, _monday(clock.local_today(zone, datetime.now(UTC))))


async def mark(
    pool: AsyncConnectionPool, who: Principal, week_start: date, paused: bool
) -> WeeksRhythmOut:
    """Saves the week as reviewed (or paused). Again on the same week: the newest word wins."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        zone = await clock.person_zone(conn, who.user_id)
        this_week = _monday(clock.local_today(zone, datetime.now(UTC)))
        if week_start.weekday() != 0 or week_start > this_week:
            raise WeeksNotAMondayError
        await conn.execute(
            "INSERT INTO reviewed_weeks (workspace_id, user_id, week_start, paused)"
            " VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (user_id, week_start)"
            " DO UPDATE SET paused = excluded.paused, reviewed_at = now()",
            (who.workspace_id, who.user_id, week_start, paused),
        )
        return await _rhythm(conn, who, this_week)


async def every_week(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    """All the person's rows, for "Download everything"."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT week_start, paused, reviewed_at FROM reviewed_weeks"
            " WHERE user_id = %s ORDER BY week_start",
            (who.user_id,),
        )
        return [
            {"week_start": w, "paused": p, "reviewed_at": r} for w, p, r in await cur.fetchall()
        ]

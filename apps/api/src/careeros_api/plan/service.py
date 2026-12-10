"""The plan: a weekly target against real counts, a day plan with a time budget, the "be findable"
reminder, a calm line about silence and rejections, and a weekly summary to copy.

Ported from careeros applications/week_plan.py: the week runs Monday to Sunday and the actual
number is the applications really sent (the insights count, never a board's date). Weeks and days
follow the time zone the browser sends; without one, UTC. Nothing here sends anything.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights import repo as insights_repo
from careeros_api.plan import repo
from careeros_api.plan.schemas import (
    DayOut,
    DayTask,
    FindableOut,
    WeeklyPlanIn,
    WeeklyPlanOut,
    WeekOut,
)
from careeros_api.platform.db import scoped_tx

LOOK_BACK = timedelta(days=30)  # for the rejection line; longer than any week
# shortcut: replies and interviews this week only count applications saved or sent in the last 30
# days (the insights query); give the week its own query if older ones often answer late.
FINDABLE_EVERY = timedelta(days=14)
SNOOZE = timedelta(days=7)

Row = dict[str, Any]


async def plan(pool: AsyncConnectionPool, who: Principal, tz: str) -> WeeklyPlanOut:
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get(conn, who.workspace_id, who.user_id)
        apps = await insights_repo.applications(conn, who.workspace_id, now - LOOK_BACK)
    return build(row, apps, now, ZoneInfo(tz))


async def stored_plan(pool: AsyncConnectionPool, who: Principal) -> Row | None:
    """The person's saved plan as stored (targets, day tasks, findable dates), for the export."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await repo.get(conn, who.workspace_id, who.user_id)


async def save(
    pool: AsyncConnectionPool, who: Principal, tz: str, body: WeeklyPlanIn
) -> WeeklyPlanOut:
    values = body.model_dump()
    values["day_tasks"] = values.pop("tasks")
    values["day"] = datetime.now(ZoneInfo(tz)).date()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.save(conn, values | {"workspace_id": who.workspace_id, "user_id": who.user_id})
    return await plan(pool, who, tz)


async def findable(
    pool: AsyncConnectionPool, who: Principal, tz: str, action: Literal["done", "snooze"]
) -> WeeklyPlanOut:
    now = datetime.now(UTC)
    values = {"done_at": now, "snoozed_until": None}
    if action == "snooze":
        values = {"done_at": None, "snoozed_until": now + SNOOZE}
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.set_findable(
            conn, values | {"workspace_id": who.workspace_id, "user_id": who.user_id}
        )
    return await plan(pool, who, tz)


def build(row: Row | None, apps: list[Row], now: datetime, zone: ZoneInfo) -> WeeklyPlanOut:
    """The plan from the stored row (None = nothing set yet) and the insights rows."""
    row = row or {}
    today = now.astimezone(zone).date()
    monday = today - timedelta(days=today.weekday())
    week_from, day_from = _start(monday, zone), _start(today, zone)
    week = WeekOut(
        week_start=monday,
        applications_target=row.get("applications_target"),
        messages_target=row.get("messages_target"),
        applied=_since(apps, "sent", week_from),
        replies=_since(apps, "first_reply_at", week_from),
        interviews=_since(apps, "interview_at", week_from),
    )
    tasks = [DayTask(**t) for t in row.get("day_tasks") or []] if row.get("day") == today else []
    day = DayOut(
        day=today,
        minutes=row.get("day_minutes"),
        tasks=tasks,
        applied=_since(apps, "sent", day_from),
        summary=_day_summary(tasks, _since(apps, "sent", day_from)),
    )
    return WeeklyPlanOut(
        time_zone=zone.key,
        week=week,
        day=day,
        findable=_findable(row, now),
        rejection_line=rejection_line(apps, now),
        weekly_summary=weekly_summary(week),
    )


def rejection_line(apps: list[Row], now: datetime) -> str:
    sent = [r for r in apps if r["sent"] is not None and r["sent"] >= now - LOOK_BACK]
    if not sent:
        return (
            "Silence and rejections are a normal part of every job search. "
            "They say little about you."
        )
    silent = sum(r["first_reply_at"] is None for r in sent)
    rejected = sum(r["stage"] == "rejected" for r in sent)
    return (
        f"Silence and rejections are normal. Of the {_n(len(sent), 'application')} you sent in "
        f"the last 30 days, {silent} {'has' if silent == 1 else 'have'} no reply yet and "
        f"{rejected} ended in a rejection."
    )


def weekly_summary(week: WeekOut) -> str:
    target = f" (my plan: {week.applications_target})" if week.applications_target else ""
    text = (
        f"My job search, week of {week.week_start.day} {week.week_start:%b}: "
        f"I sent {_n(week.applied, 'application')}{target} and got "
        f"{_n(week.replies, 'reply', 'replies')} and {_n(week.interviews, 'interview')}."
    )
    if week.messages_target:
        text += f" I planned {_n(week.messages_target, 'message')}."
    return text


def _day_summary(tasks: list[DayTask], applied: int) -> str:
    sent = f"{_n(applied, 'application')} sent"
    if not tasks:
        return f"Today: {sent}."
    done = sum(task.done for task in tasks)
    return f"Today: {done} of {_n(len(tasks), 'planned task')} done and {sent}."


def _findable(row: Row, now: datetime) -> FindableOut:
    done, snoozed = row.get("findable_done_at"), row.get("findable_snoozed_until")
    due = (done is None or now - done >= FINDABLE_EVERY) and (snoozed is None or now >= snoozed)
    return FindableOut(due=due, last_done_at=done, snoozed_until=snoozed)


def _start(day: date, zone: ZoneInfo) -> datetime:
    """Midnight at the start of `day` in that zone."""
    return datetime.combine(day, time(), zone)


def _since(apps: list[Row], key: str, start: datetime) -> int:
    return sum(r[key] is not None and r[key] >= start for r in apps)


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else many or one + 's'}"

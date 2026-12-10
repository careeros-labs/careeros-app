"""The plan: a weekly target against real counts, a day plan, the "be findable" reminder, the calm
line about silence and rejections, and a weekly summary to copy. Fictional data only.

Ported from careeros applications/week_plan.py and tests/applications/test_week_plan.py: the
Monday week and plan against actual; the old per-week rows, days and skip became one standing
target per person.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.plan.service import build
from careeros_api.platform.db import scoped_tx
from tests.conftest import World

CHICAGO = "America/Chicago"
# Monday 14 Dec 03:00 UTC is still Sunday 13 Dec 21:00 in Chicago.
LATE_SUNDAY = datetime(2026, 12, 14, 3, 0, tzinfo=UTC)


def sent(at: datetime, reply: datetime | None = None, stage: str = "applied") -> dict[str, Any]:
    """A row as the insights query gives it."""
    return {
        "stage": stage,
        "created_at": at,
        "sent": at,
        "first_reply_at": reply,
        "interview_at": None,
    }


def test_co_trk_04_week_is_monday_to_sunday_in_your_time_zone() -> None:
    rows = [sent(datetime(2026, 12, 13, 20, 0, tzinfo=UTC))]  # Sunday afternoon in Chicago
    chicago = build(None, rows, LATE_SUNDAY, ZoneInfo(CHICAGO))
    utc = build(None, rows, LATE_SUNDAY, ZoneInfo("UTC"))
    assert (chicago.week.week_start, chicago.week.applied) == (date(2026, 12, 7), 1)
    assert (utc.week.week_start, utc.week.applied) == (date(2026, 12, 14), 0)
    assert chicago.day.day == date(2026, 12, 13)
    assert chicago.day.applied == 1


def test_co_trk_04_day_tasks_belong_to_their_day_only() -> None:
    row: dict[str, Any] = {
        "applications_target": 10,
        "messages_target": 5,
        "day": date(2026, 12, 12),
        "day_minutes": 60,
        "day_tasks": [{"text": "Apply to Example Bank", "done": True}],
        "findable_done_at": None,
        "findable_snoozed_until": None,
    }
    saturday = build(row, [], datetime(2026, 12, 12, 18, 0, tzinfo=UTC), ZoneInfo(CHICAGO))
    assert [task.text for task in saturday.day.tasks] == ["Apply to Example Bank"]
    assert saturday.day.minutes == 60
    assert saturday.day.summary == "Today: 1 of 1 planned task done and 0 applications sent."
    sunday = build(row, [], LATE_SUNDAY, ZoneInfo(CHICAGO))
    assert (sunday.day.tasks, sunday.day.minutes) == ([], 60)  # the time budget stays
    assert sunday.day.summary == "Today: 0 applications sent."


def test_be_findable_every_14_days_or_after_a_snooze() -> None:
    now = LATE_SUNDAY

    def due(done: timedelta | None, snoozed: timedelta | None) -> bool:
        row = {
            "findable_done_at": now - done if done is not None else None,
            "findable_snoozed_until": now + snoozed if snoozed is not None else None,
        }
        return build(row, [], now, ZoneInfo("UTC")).findable.due

    assert build(None, [], now, ZoneInfo("UTC")).findable.due  # never done
    assert not due(timedelta(days=13, hours=23), None)
    assert due(timedelta(days=14), None)
    assert not due(timedelta(days=20), timedelta(hours=1))
    assert due(timedelta(days=20), timedelta(hours=-1))


def test_rejection_line_uses_real_counts_or_a_neutral_sentence() -> None:
    zone = ZoneInfo("UTC")
    assert build(None, [], LATE_SUNDAY, zone).rejection_line == (
        "Silence and rejections are a normal part of every job search. They say little about you."
    )
    days = [LATE_SUNDAY - timedelta(days=n) for n in (2, 5, 9, 40)]
    rows = [
        sent(days[0]),
        sent(days[1], reply=days[0], stage="rejected"),
        sent(days[2], reply=days[1], stage="screening"),
        sent(days[3]),  # older than 30 days: not counted
    ]
    assert build(None, rows, LATE_SUNDAY, zone).rejection_line == (
        "Silence and rejections are normal. Of the 3 applications you sent in the last 30 days, "
        "1 has no reply yet and 1 ended in a rejection."
    )


def test_weekly_summary_is_plain_text_with_real_numbers() -> None:
    row: dict[str, Any] = {"applications_target": 10, "messages_target": 5}
    monday = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
    rows = [sent(monday, reply=monday + timedelta(days=1)), sent(monday - timedelta(days=3))]
    out = build(row, rows, LATE_SUNDAY, ZoneInfo(CHICAGO))
    assert out.weekly_summary == (
        "My job search, week of 7 Dec: I sent 1 application (my plan: 10) and got 1 reply "
        "and 0 interviews. I planned 5 messages."
    )


@pytest.mark.anyio
async def test_h7_plans_are_isolated_by_row_level_security(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    async with scoped_tx(
        app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
    ) as conn:
        await conn.execute(
            "INSERT INTO plans (workspace_id, user_id, applications_target) VALUES (%s, %s, 3)"
            " ON CONFLICT (workspace_id, user_id) DO NOTHING",
            (world.ravi.workspace_id, world.ravi.user_id),
        )
    async with scoped_tx(
        app_pool, user_id=world.meera.user_id, workspace_id=world.meera.workspace_id
    ) as conn:
        cur = await conn.execute(
            "SELECT count(*) FROM plans WHERE user_id = %s", (world.ravi.user_id,)
        )
        row = await cur.fetchone()
        assert row == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(
                "INSERT INTO plans (workspace_id, user_id) VALUES (%s, %s)",
                (world.ravi.workspace_id, world.ravi.user_id),
            )

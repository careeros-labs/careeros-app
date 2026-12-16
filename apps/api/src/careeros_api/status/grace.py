"""H-1B 60-day grace period after work ends: 8 CFR 214.1(l)(2), up to 60 consecutive days or until
the I-94 end date, whichever is shorter. A count and an estimate, never a legal answer."""

from datetime import date, timedelta

from careeros_api.status.schemas import H1bGraceOut


def warning_for(days_left: int, warn_at: list[int]) -> str | None:
    """Our own reminder, once inside the closest warn_at mark; none after the date has passed."""
    marks = [m for m in warn_at if days_left <= m]
    if days_left < 0 or not marks:
        return None
    return f"{min(marks)} days or fewer left (a CareerOS reminder, not a legal deadline)."


def grace(last_work_day: date, i94_end: date | None, today: date, days: int) -> H1bGraceOut | None:
    """None when the last work day is still ahead: work has not ended, so there is no clock.
    `days` is the grace period of the rule in force (clocks.in_force_value)."""
    if last_work_day > today:
        return None
    ends_on = last_work_day + timedelta(days=days)
    if i94_end is not None:
        ends_on = min(ends_on, i94_end)
    total = max(0, (ends_on - last_work_day).days)
    return H1bGraceOut(
        last_work_day=last_work_day,
        i94_end=i94_end,
        ends_on=ends_on,
        total_days=total,
        days_used=min(total, max(0, (today - last_work_day).days)),
        days_left=max(0, (ends_on - today).days),
        ended=today > ends_on,
        note="",  # filled by the caller from rules/status_clocks.json
        source="",
    )

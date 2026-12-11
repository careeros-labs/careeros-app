"""CPT months: whole months of full-time CPT, from the dates the person typed. 12 months or more
of full-time CPT ends OPT eligibility (rule in rules/status_clocks.json). An estimate, never a
decision about anyone's case. shortcut: one CPT period only, add more when a person needs it."""

import calendar
from datetime import date
from typing import Any

from careeros_api.status.grace import warning_for
from careeros_api.status.schemas import StatusCptOut


def add_months(start: date, months: int) -> date:
    index = start.year * 12 + start.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))


def _months(start: date, end: date) -> int:
    whole = (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)
    return max(0, whole)


def cpt_clock(
    start: date, end: date | None, today: date, limit: int, rule: dict[str, Any]
) -> StatusCptOut:
    mark = add_months(start, limit)
    counted_to = min(end, today) if end else today
    over = counted_to >= mark
    running = end is None or end > today
    days_left = (mark - today).days if running and (end is None or end >= mark) else None
    return StatusCptOut(
        cpt_start=start,
        cpt_end=end,
        months_used=max(limit, _months(start, counted_to)) if over else _months(start, counted_to),
        limit_months=limit,
        reaches_limit_on=mark,
        over_limit=over,
        days_left=days_left,
        warning=None if days_left is None else warning_for(days_left, rule["warn_at"]),
        eligibility_note=rule["note"] if over else None,
        source=rule["source"],
        source_url=rule["source_url"],
    )

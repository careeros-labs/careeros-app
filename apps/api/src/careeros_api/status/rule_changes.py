"""When a status rule last changed state, so a date saved before that is asked about again."""

from datetime import date
from functools import cache
from typing import Any

from careeros_api.status.rules_file import rules


def last_change_of(entries: list[dict[str, Any]]) -> date | None:
    """The newest date a rule changed state: its state_since, or the date it was published or
    blocked. A rule in force with neither has not changed since we began to record."""
    found = [r.get("state_since") or r.get("date") for r in entries]
    dates = [date.fromisoformat(d) for d in found if d]
    return max(dates) if dates else None


@cache
def last_change() -> date | None:
    return last_change_of(rules()["rules"])

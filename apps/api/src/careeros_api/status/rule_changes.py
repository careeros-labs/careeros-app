"""When a status rule last changed state, so a date saved before that is asked about again."""

from datetime import date
from functools import cache
from typing import Any

from careeros_api.status.rules_file import rules
from careeros_api.status.work_rules import file


def last_change_of(entries: list[dict[str, Any]], status: str | None = None) -> date | None:
    """The newest date a rule changed state: its state_since, or the date it was published or
    blocked. A rule in force with neither has not changed since we began to record. With a
    `status`, only the rules that touch that status count."""
    found = [
        r.get("state_since") or r.get("date")
        for r in entries
        if status is None or status in r["affects_status"]
    ]
    dates = [date.fromisoformat(d) for d in found if d]
    return max(dates) if dates else None


@cache
def last_change() -> date | None:
    return last_change_of(rules()["rules"])


def last_change_for(status: str | None) -> date | None:
    """The newest state change of a rule in either file that touches this work status."""
    if status is None:
        return None
    found = [
        d
        for d in (
            last_change_of(rules()["rules"], status),
            last_change_of(file()["rules"], status),
        )
        if d
    ]
    return max(found) if found else None

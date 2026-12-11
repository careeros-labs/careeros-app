"""CO-LEGAL-04: when each rules file about the law or money was last checked, read from the file's
own dates. A file with no date is "not checked", never assumed fresh. Older than 90 days: the
banner says the rules may have changed. Read only; the files are not changed here."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

RULES = Path(__file__).resolve().parents[3] / "rules"
STALE_AFTER_DAYS = 90
State = Literal["fresh", "stale", "not_checked"]
# key, plain name, file. The date is the file's "checked", or the oldest "checked_on" of its facts.
FILES = (
    ("work_status_us", "Which work a US work status allows", "work_status_us.json"),
    ("status_clocks", "Work permit clocks", "status_clocks.json"),
    ("work_authorization", "Words in job posts about who may be hired", "work_authorization.json"),
    ("rate_assumptions", "Pay and tax numbers behind the rate converter", "rate_assumptions.json"),
)


class RuleFileOut(BaseModel):
    key: str
    name: str
    last_checked: date | None = Field(description="null: the file carries no date")
    age_days: int | None
    state: State


class RulesFreshnessOut(BaseModel):
    files: list[RuleFileOut]
    banner: bool = Field(description="At least one file was last checked over 90 days ago")
    note: str


def state(checked: date | None, today: date) -> tuple[State, int | None]:
    if checked is None:
        return "not_checked", None
    age = (today - checked).days
    return ("stale" if age > STALE_AFTER_DAYS else "fresh"), age


def _checked(data: dict[str, Any]) -> date | None:
    """The file's own date; else the oldest date among its sourced items (an undated fact counts
    as unknown only when no item has a date at all)."""
    if isinstance(data.get("checked"), str):
        return date.fromisoformat(data["checked"])
    dates = [
        date.fromisoformat(item["checked_on"])
        for group in data.values()
        if isinstance(group, dict)
        for item in group.values()
        if isinstance(item, dict) and isinstance(item.get("checked_on"), str)
    ]
    return min(dates) if dates else None


def report(today: date | None = None) -> RulesFreshnessOut:
    today = today or datetime.now(UTC).date()
    files = []
    for key, name, filename in FILES:
        checked = _checked(json.loads((RULES / filename).read_text()))
        found, age = state(checked, today)
        files.append(
            RuleFileOut(key=key, name=name, last_checked=checked, age_days=age, state=found)
        )
    return RulesFreshnessOut(
        files=files,
        banner=any(f.state == "stale" for f in files),
        note="Rules about work status, permits and pay change. This shows when we last checked "
        "each list; it is general information, not legal advice.",
    )

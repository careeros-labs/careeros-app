"""More tracker numbers. Every one is defined in dictionary.py and shown by the one rule in
service.rate_of; an application with no event has no answer, and an empty group has no rate."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.insights import repo
from careeros_api.insights.schemas import MetricsOut, Rate, ResumeGroup, WeekInterviews
from careeros_api.insights.service import MATURE, _monday, rate_of
from careeros_api.platform.db import scoped_tx

Row = dict[str, Any]
NOT_RECORDED = "not recorded"


async def metrics(pool: AsyncConnectionPool, who: Principal, days: int) -> MetricsOut:
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.applications(conn, who.workspace_id, now - timedelta(days=days))
    return summarize(rows, now, days)


def share(group: list[Row], field: str, now: datetime) -> Rate:
    """How many sent applications in `group` have `field` set; final once all are 30 days old."""
    mature = all(r["sent"] <= now - MATURE for r in group)
    return rate_of(sum(bool(r[field]) for r in group), len(group), mature=mature)


def summarize(rows: list[Row], now: datetime, days: int) -> MetricsOut:
    since = now - timedelta(days=days)
    sent = [r for r in rows if r["sent"] is not None and r["sent"] >= since]
    return MetricsOut(
        days=days,
        since=since,
        applied=len(sent),
        positive_response=share(sent, "positive", now),
        screen=share(sent, "screened", now),
        interviews_per_week=_interviews_per_week(sent, since, now),
        by_resume=_by_resume(sent, now),
    )


def _interviews_per_week(sent: list[Row], since: datetime, now: datetime) -> list[WeekInterviews]:
    weeks = Counter(
        _monday(r["interview_at"].astimezone(UTC).date()) for r in sent if r["interview_at"]
    )
    week = _monday(since.date())
    while week <= now.date():
        weeks[week] += 0  # a quiet week shows as 0
        week += timedelta(weeks=1)
    return [WeekInterviews(week_start=w, interviews=n) for w, n in sorted(weeks.items())]


def resume_key(row: Row) -> str:
    return str(row["resume_id"]) if row["resume_id"] else NOT_RECORDED


def resume_labels(rows: list[Row]) -> dict[str, str]:
    """Resume key -> file name; a name two files share gets the day it was added, then a number."""
    found = {resume_key(r): r for r in rows if r["resume_id"]}
    names = Counter(r["resume"] for r in found.values())
    labels = {NOT_RECORDED: NOT_RECORDED}
    seen: Counter[str] = Counter()
    for key, r in sorted(found.items(), key=lambda kv: (kv[1]["resume_on"], kv[0])):
        label = r["resume"]
        if names[label] > 1:
            seen[label] += 1
            label = f"{label} (added {r['resume_on']:%d %b}, #{seen[label]})"
        labels[key] = label
    return labels


def _by_resume(sent: list[Row], now: datetime) -> list[ResumeGroup]:
    groups: defaultdict[str, list[Row]] = defaultdict(list)
    for row in sent:
        groups[resume_key(row)].append(row)
    labels = resume_labels(sent)
    return [
        ResumeGroup(
            key=key,
            label=labels[key],
            applied=len(group),
            applied_to_reply=share(group, "replied", now),
            applied_to_positive=share(group, "positive", now),
            applied_to_interview=share(group, "interviewed", now),
        )
        for key, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), labels[kv[0]]))
    ]

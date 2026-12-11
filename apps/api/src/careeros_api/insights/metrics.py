"""More tracker numbers. Every one is defined in dictionary.py and shown by the one rule in
service.rate_of; an application with no event has no answer, and an empty group has no rate."""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg_pool import AsyncConnectionPool

from careeros_api.channels import plan
from careeros_api.channels.service import _counts as channel_counts
from careeros_api.identity import Principal
from careeros_api.insights import repo
from careeros_api.insights.schemas import (
    ChannelShare,
    MetricsOut,
    PredictorsOut,
    Rate,
    ResumeGroup,
    SpeedBucket,
    VendorSpeed,
    WeekInterviews,
)
from careeros_api.insights.service import MATURE, _days, _monday, _weekly, rate_of
from careeros_api.jobs.requisitions import norm_title
from careeros_api.platform.db import scoped_tx

Row = dict[str, Any]
SPEED_FROM = 30  # a bucket shows its percent only from this many counted applications
BUCKETS = (
    ("same_day", "Same day", 0, 0),
    ("days_1_3", "1-3 days", 1, 3),
    ("days_4_7", "4-7 days", 4, 7),
    ("longer", "Longer", 8, None),
)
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
        vendor_reply_speed=_vendor_speed(sent, now),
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


def _vendor_speed(sent: list[Row], now: datetime) -> list[VendorSpeed]:
    groups: defaultdict[str, list[Row]] = defaultdict(list)
    for row in sent:
        if row["vendor_key"]:  # the vendor scorecard's own identity
            groups[row["vendor_key"]].append(row)
    out = []
    for group in sorted(groups.values(), key=lambda g: (-len(g), g[0]["vendor"])):
        waits: list[int | None] = []  # None: no reply and old enough to call it silence
        waiting = 0
        for r in group:
            if r["first_reply_at"]:
                waits.append(_days(r["sent"], r["first_reply_at"]))
            elif r["replied"]:
                continue  # replied at an unknown time: counted in neither
            elif r["sent"] <= now - MATURE:
                waits.append(None)
            else:
                waiting += 1
        out.append(
            VendorSpeed(
                vendor=group[0]["vendor"],
                applications=len(group),
                buckets=[
                    *(_bucket(waits, k, label, lo, hi) for k, label, lo, hi in BUCKETS),
                    _bucket(waits, "no_reply", "No reply", None, None),
                ],
                still_waiting=waiting,
            )
        )
    return out


def _bucket(
    waits: list[int | None], key: str, label: str, low: int | None, high: int | None
) -> SpeedBucket:
    """waits: days to the first reply, None for silence. low None means the silence bucket."""
    n = sum(
        (w is None) if low is None else (w is not None and low <= w and (high is None or w <= high))
        for w in waits
    )
    return SpeedBucket(
        key=key,  # type: ignore[arg-type]
        label=label,
        count=n,
        share=n / len(waits) if len(waits) >= SPEED_FROM else None,
    )


NOTE = (
    "These describe your search. A number here does not prove it causes a hire; people with more"
    " interviews per week tend to get more offers, nothing more."
)


async def predictors(pool: AsyncConnectionPool, who: Principal, days: int) -> PredictorsOut:
    now = datetime.now(UTC)
    since = now - timedelta(days=days)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.applications(conn, who.workspace_id, since)
        by_channel = await channel_counts(conn, who.workspace_id, since)
    sent = [r for r in rows if r["sent"] is not None and r["sent"] >= since]
    interviews = [r["interview_at"] for r in sent if r["interview_at"]]
    return PredictorsOut(
        days=days,
        applied=len(sent),
        interviews_per_week=_interviews_per_week(sent, since, now),
        applications_per_week=_weekly(sent, since, now),
        channel_mix=[
            ChannelShare(
                channel=c,
                label=plan.LABELS[c],
                share=rate_of(by_channel[c][0], len(sent), mature=False),
            )
            for c in plan.CHANNELS
            if by_channel[c][0]
        ],
        role_breadth=len({norm_title(r["title"]) for r in sent}),
        days_since_last_interview=_days(max(interviews), now) if interviews else None,
        note=NOTE,
    )

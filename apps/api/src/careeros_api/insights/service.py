"""The person's job-search numbers. Every rate is "x of n" with a 95% Wilson range; nothing is
guessed: an application with no reply event has no reply, and an empty group has no rate."""

import math
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args

from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import ApplicationStage
from careeros_api.identity import Principal
from careeros_api.insights import repo
from careeros_api.insights.schemas import (
    Breakdown,
    InsightsOut,
    Rate,
    ReplyByDay,
    StageCount,
    WeekCount,
)
from careeros_api.platform.db import scoped_tx

Z = 1.959963984540054  # 95%
RANGE_FROM = 5
PERCENT_FROM = 30
MEDIAN_FROM = 5
REPLY_DAYS = (7, 14, 30)
MATURE = timedelta(days=30)
OFFER_MATURE = timedelta(days=60)

Row = dict[str, Any]


async def insights(pool: AsyncConnectionPool, who: Principal, days: int) -> InsightsOut:
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.applications(conn, who.workspace_id, now - timedelta(days=days))
    return summarize(rows, now, days)


def summarize(rows: list[Row], now: datetime, days: int) -> InsightsOut:
    since = now - timedelta(days=days)
    sent = [r for r in rows if r["sent"] is not None and r["sent"] >= since]
    interviewed = [r for r in sent if r["interviewed"]]
    reply, interview = _funnel(sent, now)
    stages = Counter(r["stage"] for r in sent)
    waits = [_days(r["sent"], r["first_reply_at"]) for r in sent if r["first_reply_at"]]
    return InsightsOut(
        days=days,
        since=since,
        saved=sum(r["created_at"] >= since for r in rows),
        applied=len(sent),
        stages=[StageCount(stage=s, count=stages[s]) for s in get_args(ApplicationStage)],
        applied_to_reply=reply,
        applied_to_interview=interview,
        interview_to_offer=rate_of(
            sum(r["offered"] for r in interviewed),
            len(interviewed),
            # An imported interview has no known time, so it is never judged final.
            mature=all(
                r["interview_at"] is not None and r["interview_at"] <= now - OFFER_MATURE
                for r in interviewed
            ),
        ),
        replied_by_day=[replied_by(sent, now, d) for d in REPLY_DAYS],
        median_days_to_first_reply=(
            float(statistics.median(waits)) if len(waits) >= MEDIAN_FROM else None
        ),
        timed_replies=len(waits),
        by_source=_breakdown(sent, now, lambda r: [r["source"]]),
        by_tax_term=_breakdown(sent, now, _tax_terms),
        by_poster_kind=_breakdown(sent, now, lambda r: [r["poster_kind"] or "unknown"]),
        weekly=_weekly(sent, since, now),
    )


def rate_of(numerator: int, denominator: int, *, mature: bool) -> Rate:
    low = high = rate = None
    text = f"{numerator} of {denominator}"
    if denominator >= RANGE_FROM:
        low, high = wilson(numerator, denominator)
        if denominator >= PERCENT_FROM:
            rate = numerator / denominator
            text = f"{_percent(rate)}% ({_percent(low)}-{_percent(high)}%)"
        else:
            text += f" ({_percent(low)}-{_percent(high)}%)"
    return Rate(
        numerator=numerator,
        denominator=denominator,
        rate=rate,
        wilson_low=low,
        wilson_high=high,
        enough_data=rate is not None,
        maturity="final" if mature and denominator else "still_open",
        text=text,
    )


def wilson(numerator: int, denominator: int) -> tuple[float, float]:
    """The 95% Wilson score interval for numerator of denominator (denominator > 0)."""
    p = numerator / denominator
    z2 = Z * Z
    centre = p + z2 / (2 * denominator)
    margin = Z * math.sqrt(p * (1 - p) / denominator + z2 / (4 * denominator * denominator))
    scale = 1 + z2 / denominator
    # The formula gives exactly 0 and 1 at the ends; rounding can step just outside.
    return max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)


def _percent(share: float) -> int:
    return math.floor(share * 100 + 0.5)


def _funnel(group: list[Row], now: datetime) -> tuple[Rate, Rate]:
    """applied → any reply and applied → interview for one group of sent applications."""
    mature = all(r["sent"] <= now - MATURE for r in group)
    replied = sum(r["replied"] for r in group)
    interviewed = sum(r["interviewed"] for r in group)
    return (
        rate_of(replied, len(group), mature=mature),
        rate_of(interviewed, len(group), mature=mature),
    )


def replied_by(sent: list[Row], now: datetime, day: int) -> ReplyByDay:
    """Only applications at least `day` days old count, so silence that may still end is never
    counted as silence."""
    # Calendar days on both sides, and only once day `day` has fully ended, so a case never flips
    # from "no reply" to "reply" later.
    # A reply with no known time (an imported stage) can be judged neither way, so it is left out.
    old = [
        r
        for r in sent
        if _days(r["sent"], now) > day and not (r.get("replied") and r["first_reply_at"] is None)
    ]
    hit = sum(
        r["first_reply_at"] is not None and _days(r["sent"], r["first_reply_at"]) <= day
        for r in old
    )
    return ReplyByDay(day=day, rate=rate_of(hit, len(old), mature=True))


def _days(start: datetime, end: datetime) -> int:
    """Calendar days in UTC."""
    return (end.astimezone(UTC).date() - start.astimezone(UTC).date()).days


def _tax_terms(row: Row) -> list[str]:
    """A job may allow several terms, so it counts once under each; unknown when none is stated."""
    terms = row["tax_terms"]
    return [str(t) for t in terms] if isinstance(terms, list) and terms else ["unknown"]


def _breakdown(
    sent: list[Row], now: datetime, keys: Callable[[Row], Iterable[str]]
) -> list[Breakdown]:
    groups: defaultdict[str, list[Row]] = defaultdict(list)
    for row in sent:
        for key in keys(row):
            groups[key].append(row)
    out = []
    for key, group in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        reply, interview = _funnel(group, now)
        out.append(
            Breakdown(
                key=key, applied=len(group), applied_to_reply=reply, applied_to_interview=interview
            )
        )
    return out


def _weekly(sent: list[Row], since: datetime, now: datetime) -> list[WeekCount]:
    weeks = Counter(_monday(r["sent"].astimezone(UTC).date()) for r in sent)
    week = _monday(since.date())
    while week <= now.date():
        weeks[week] += 0  # weeks with nothing sent still show, as 0
        week += timedelta(weeks=1)
    return [WeekCount(week_start=w, applied=n) for w, n in sorted(weeks.items())]


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())

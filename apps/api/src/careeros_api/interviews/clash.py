"""G1: do two interview rounds clash? They overlap, or one starts less than 30 minutes after the
other ends (no time to get from one call to the next). Times are compared as moments (UTC), so
rounds written in different time zones compare correctly. A warning only: nothing is blocked."""

from datetime import datetime, timedelta
from typing import Literal

ClashKind = Literal["overlap", "too_close"]
BUFFER = timedelta(minutes=30)
NO_END = timedelta(hours=1)  # as the prep plan: a round without an end counts as one hour
Span = tuple[datetime, datetime | None]


def kind(a: Span, b: Span) -> ClashKind | None:
    a_start, a_end = a[0], a[1] or a[0] + NO_END
    b_start, b_end = b[0], b[1] or b[0] + NO_END
    if a_start < b_end and b_start < a_end:
        return "overlap"
    gap = b_start - a_end if b_start >= a_end else a_start - b_end
    return "too_close" if gap < BUFFER else None

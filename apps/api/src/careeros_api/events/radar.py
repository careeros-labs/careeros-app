"""L2 events radar (R-417, book old-app.md row L2): does a text announce a hiring event, and on
which day? Rules only. The text is data from mail or job posts: it is matched, never followed.

A day counts only when it is written near the event words (a long post names other dates too). A
day without a year is the next one on or after the day the text was seen ("Jan 5" seen in
December is next January). A day like 03/04 is not read: it means different days in different
countries.
"""

import re
from datetime import date, timedelta
from typing import NamedTuple

_KIND = re.compile(
    r"\b(career fair|job fair|hiring event|hiring fair|virtual fair|recruiting event"
    r"|networking event|open house|meetup|meet-up)\b",
    re.IGNORECASE,
)
_ONLINE = re.compile(r"\b(virtual|online|zoom|webinar|microsoft teams|ms teams)\b", re.IGNORECASE)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DAY = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b"
    r"(?:,?\s+(\d{4})\b)?|\b(\d{4})-(\d{2})-(\d{2})\b",
    re.IGNORECASE,
)
WINDOW = 200  # characters on each side of the event words


class Found(NamedTuple):
    kind: str
    day: date | None
    online: bool


def found_in(text: str, seen: date) -> Found | None:
    match = _KIND.search(text)
    if match is None:
        return None
    near = text[max(0, match.start() - WINDOW) : match.end() + WINDOW]
    day = next((d for m in _DAY.finditer(near) if (d := _day(m, seen)) is not None), None)
    kind = match[1].lower().replace("meet-up", "meetup")
    return Found(kind=kind, day=day, online=_ONLINE.search(near) is not None)


def _day(m: re.Match[str], seen: date) -> date | None:
    try:
        if m[4]:
            return date(int(m[4]), int(m[5]), int(m[6]))
        month, number = _MONTHS.index(m[1][:3].lower()) + 1, int(m[2])
        if m[3]:
            return date(int(m[3]), month, number)
        day = date(seen.year, month, number)
        return day if day >= seen - timedelta(days=1) else day.replace(year=day.year + 1)
    except ValueError:
        return None  # "Feb 30" is no day, nor "Feb 29" rolled into a year without one

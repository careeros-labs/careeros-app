# The text-line reader is ported from the old CareerOS inbox/intake.py interview_moment.
"""An interview invite in a mail becomes a proposed round: start, end, time zone, place, link and
organizer. It is only a proposal; the person confirms it. When the time is unclear (no time
zone, two options, a repeating meeting, a weekday that does not fit the date) the answer is a
plain refusal, never a guess."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from careeros_api.mailrules.message import MAX_CALENDAR, Message, quote, unquoted, visible_text
from careeros_api.mailrules.sorting import classify

FIELD = 200
LINK = 500
# Outlook writes Windows zone names in TZID.
WINDOWS_ZONES = {
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "US Mountain Standard Time": "America/Phoenix",
    "Pacific Standard Time": "America/Los_Angeles",
    "India Standard Time": "Asia/Kolkata",
    "GMT Standard Time": "Europe/London",
    "Coordinated Universal Time": "UTC",
}


@dataclass(frozen=True)
class InterviewProposal:
    starts_at: datetime  # in UTC
    time_zone: str  # the IANA zone the invite was written in
    source: Literal["calendar_file", "mail_text"]
    ends_at: datetime | None = None
    title: str | None = None
    place: str | None = None
    meeting_link: str | None = None
    organizer: str | None = None
    quote: str = ""


Answer = tuple[InterviewProposal | None, str]


def propose_interview(message: Message) -> Answer:
    """A proposed round from the mail's calendar file, else from a written line such as
    "Tue Mar 16 at 10:30 AM CT"; or None and the reason in plain words."""
    if classify(message).category != "interview":
        return None, "This is not an interview mail."
    for attachment in message.attachments:
        if attachment.content_type == "text/calendar" or attachment.name.lower().endswith(".ics"):
            return from_calendar(attachment.data)
    text = f"{message.subject}\n{unquoted(visible_text(message))}"
    return from_text(text, message.date)


def _local(naive: datetime, zone_name: str) -> tuple[datetime | None, str]:
    """A wall-clock time in a zone, as UTC; refused when the zone is unknown or a clock change
    skips or repeats that hour."""
    try:
        zone = ZoneInfo(zone_name)
    except ZoneInfoNotFoundError, ValueError:
        return None, f"The time zone {zone_name[:60]!r} is not known."
    local = naive.replace(tzinfo=zone)
    back = local.astimezone(UTC).astimezone(zone).replace(tzinfo=None)
    if back != naive or local.replace(fold=1).utcoffset() != local.utcoffset():
        return None, "The time falls in a clock change, so it could mean two different hours."
    return local.astimezone(UTC), ""


# --- calendar files (.ics) --------------------------------------------------------------------

_CONTENT_LINE = re.compile(r"([A-Za-z0-9-]{1,40})((?:;[^:\n]{0,500})?):(.*)")
_STAMP = re.compile(r"(\d{8})T(\d{6})(Z?)")
_TZID = re.compile(r"TZID=\"?([^\";:]{1,80})", re.I)
_DURATION = re.compile(r"P(?:(\d{1,3})D)?(?:T(?:(\d{1,3})H)?(?:(\d{1,4})M)?)?")
_URL = re.compile(r"https://[^\s<>\"'\\]{1,490}")
Event = dict[str, tuple[str, str]]


def from_calendar(data: bytes) -> Answer:
    if not data or len(data) > MAX_CALENDAR:
        return None, "The calendar file is empty or too big to read."
    text = re.sub(r"\r?\n[ \t]", "", data.decode("utf-8", "replace"))
    method, events = _events(text.splitlines())
    if method == "CANCEL":
        return None, "This invite cancels a meeting."
    if len(events) != 1:
        many = "holds more than one event" if events else "holds no event"
        return None, f"The calendar file {many}; add the round yourself."
    event = events[0]
    if event.keys() & {"RRULE", "RDATE", "RECURRENCE-ID"}:
        return None, "The meeting repeats; add the round yourself."
    start, zone, why = _calendar_time(*event.get("DTSTART", ("", "")))
    if start is None:
        return None, why
    end, why = _calendar_end(event, start)
    if why:
        return None, why
    return _calendar_proposal(event, start, end, zone), ""


def _events(lines: list[str]) -> tuple[str, list[Event]]:
    method, events = "", list[Event]()
    current: Event | None = None
    for line in lines[:5_000]:
        m = _CONTENT_LINE.match(line)
        if not m:
            continue
        name, params, value = m[1].upper(), m[2], m[3].strip()
        if (name, value.upper()) == ("BEGIN", "VEVENT"):
            current = {}
        elif (name, value.upper()) == ("END", "VEVENT") and current is not None:
            events.append(current)
            current = None
        elif name == "METHOD":
            method = value.upper()
        elif current is not None:
            current.setdefault(name, (params, value))
    return method, events


def _calendar_time(params: str, value: str) -> tuple[datetime | None, str, str]:
    """-> (start in UTC, zone name, '') or (None, '', why)."""
    if "VALUE=DATE" in params.upper().replace("VALUE=DATE-TIME", "") or re.fullmatch(
        r"\d{8}", value
    ):
        return None, "", "An all-day event has no start time; add the time yourself."
    m = _STAMP.fullmatch(value)
    try:
        naive = datetime.strptime(m[1] + m[2], "%Y%m%d%H%M%S") if m else None
    except ValueError:
        naive = None
    if m is None or naive is None:
        return None, "", "The start time in the calendar file cannot be read."
    if m[3]:
        return naive.replace(tzinfo=UTC), "UTC", ""
    tzid = _TZID.search(params)
    if not tzid:
        return None, "", "The time has no time zone, so it could mean any place."
    zone = WINDOWS_ZONES.get(tzid[1].strip(), tzid[1].strip())
    start, why = _local(naive, zone)
    return start, zone, why


def _calendar_end(event: Event, start: datetime) -> tuple[datetime | None, str]:
    if "DTEND" in event:
        end, _, why = _calendar_time(*event["DTEND"])
    elif (d := _DURATION.fullmatch(event.get("DURATION", ("", ""))[1])) and any(d.groups()):
        days, hours, minutes = (int(x or 0) for x in d.groups())
        end, why = start + timedelta(days=days, hours=hours, minutes=minutes), ""
    else:
        return None, ""
    if why or end is None:
        return None, why
    return (
        (end, "")
        if start < end <= start + timedelta(days=1)
        else (None, "The end time does not fit the start.")
    )


def _unescape(value: str) -> str:
    out = re.sub(r"\\([\\;,nN])", lambda m: "\n" if m[1] in "nN" else m[1], value)
    return " ".join(out.split())[:FIELD]


def _calendar_proposal(
    event: Event, start: datetime, end: datetime | None, zone: str
) -> InterviewProposal:
    place = _unescape(event.get("LOCATION", ("", ""))[1])
    texts = (place, event.get("URL", ("", ""))[1], event.get("DESCRIPTION", ("", ""))[1])
    link = next((m[0].rstrip(".,;)") for t in texts if (m := _URL.search(t))), None)
    params, organizer = event.get("ORGANIZER", ("", ""))
    cn = re.search(r"CN=\"?([^\";:]{1,100})", params, re.I)
    mail = organizer.removeprefix("mailto:").removeprefix("MAILTO:")[:FIELD]
    who = f"{cn[1].strip()} <{mail}>" if cn and mail else (mail or None)
    return InterviewProposal(
        starts_at=start,
        ends_at=end,
        time_zone=zone,
        source="calendar_file",
        title=_unescape(event.get("SUMMARY", ("", ""))[1]) or None,
        place=None if not place or place == link else place,
        meeting_link=link[:LINK] if link else None,
        organizer=who,
    )


# --- a written line: "Tue Mar 16 at 10:30 AM CT" ---------------------------------------------

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DAY = re.compile(
    r"\b(?:(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs?(?:day)?)?|fri(?:day)?"
    r"|sat(?:urday)?|sun(?:day)?)\.?,?\s+)?(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may"
    r"|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?",
    re.I,
)
_TIME = re.compile(
    r"\b(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\b\.?|\b(\d{1,2}):([0-5]\d)\b|\b(noon)\b", re.I
)
_RANGE = re.compile(r"\s*(?:-|\u2013|to|until)\s*")
# A US zone or UTC right after the time; capitals only, so "et" inside a sentence is no zone.
_ZONE = re.compile(
    r"\s*\(?\s*(?:([ECMP])[SD]?T\b|(UTC|GMT)\b|(Eastern|Central|Mountain|Pacific)\b)"
)
_US_ZONES = {
    "E": "America/New_York",
    "C": "America/Chicago",
    "M": "America/Denver",
    "P": "America/Los_Angeles",
}
_MINUTES = re.compile(r"\b(\d{2,3})[- ]?min(?:ute)?s?\b|\b(\d)[- ]?(?:hours?|hrs?)\b", re.I)


def from_text(text: str, sent: datetime | None) -> Answer:
    days = list(_DAY.finditer(text))
    times = list(_TIME.finditer(text))
    if not days:
        return (
            None,
            "There is no date in words (like Mar 16) in the mail; a date such as 03/04 reads"
            " differently in different countries.",
        )
    if len({(d[2].lower(), int(d[3]), d[4]) for d in days}) > 1:
        return None, "The mail offers more than one day; add the one you pick."
    if not times:
        return None, "There is no time of day in the mail."
    start_time, end_time, why = _start_and_end(text, times)
    if why:
        return None, why
    zone = _ZONE.match(text, start_time.end()) or (end_time and _ZONE.match(text, end_time.end()))
    if not zone:
        return None, "There is no time zone next to the time, so it could mean any place."
    zone_name = "UTC" if zone[2] else _US_ZONES[(zone[1] or zone[3])[0]]
    day, why = _day(days[0], sent)
    if day is None:
        return None, why
    start, why = _local(datetime.combine(day, _clock(start_time).time()), zone_name)
    if start is None:
        return None, why
    end = _text_end(text, start, end_time, day, zone_name)
    return InterviewProposal(
        starts_at=start,
        ends_at=end,
        time_zone=zone_name,
        source="mail_text",
        quote=quote(text, days[0].start(), days[0].end()),
    ), ""


def _start_and_end(
    text: str, times: list[re.Match[str]]
) -> tuple[re.Match[str], re.Match[str] | None, str]:
    first = times[0]
    second = (
        times[1]
        if len(times) == 2 and _RANGE.fullmatch(text, first.end(), times[1].start())
        else None
    )
    if len(times) > (2 if second else 1):
        return first, None, "The mail offers more than one time; add the one you pick."
    for t in (first, second):
        if t is not None and t[4] and int(t[4]) <= 12:
            return first, None, "A time has no AM or PM, so it could mean two different hours."
        if t is not None and not (1 <= int(t[1]) <= 12 if t[1] else int(t[4] or 0) <= 23):
            return first, None, f"{t[0]} is not a time of day."
    return first, second, ""


def _clock(t: re.Match[str]) -> datetime:
    if t[6]:
        return datetime(1, 1, 1, 12, 0)
    if t[4]:
        return datetime(1, 1, 1, int(t[4]) % 24, int(t[5]))
    hour = int(t[1]) % 12 + (12 if t[3].lower() == "p" else 0)
    return datetime(1, 1, 1, hour % 24, int(t[2] or 0))


def _day(m: re.Match[str], sent: datetime | None) -> tuple[date | None, str]:
    month, day_number, year = _MONTHS.index(m[2][:3].lower()) + 1, int(m[3]), m[4]
    if year is None and sent is None:
        return None, "The date has no year and the mail has no date to tell it."
    try:
        day = date(int(year) if year else sent.year if sent else 1, month, day_number)
        if year is None and sent is not None and day < sent.date() - timedelta(days=1):
            day = day.replace(year=day.year + 1)  # "Jan 5" written in December means next year
    except ValueError:
        return None, f"{m[0].strip()} is not a real date."
    if m[1] and _WEEKDAYS.index(m[1][:3].lower()) != day.weekday():
        return None, f"{m[1].title()} does not fall on {day:%b} {day.day}, {day.year}."
    return day, ""


def _text_end(
    text: str, start: datetime, end_time: re.Match[str] | None, day: date, zone: str
) -> datetime | None:
    """The end from a written range ("1:15 pm - 2:00 pm"), else from a length ("30 minutes")."""
    if end_time is not None:
        end, _ = _local(datetime.combine(day, _clock(end_time).time()), zone)
        return end if end is not None and start < end else None
    if m := _MINUTES.search(text):
        minutes = int(m[1]) if m[1] else int(m[2]) * 60
        return start + timedelta(minutes=minutes) if 0 < minutes <= 480 else None
    return None

"""One interview round as a calendar file (RFC 5545), for CO-INT-03.

Only what the person entered about the round: times (UTC), the job, who they meet, the place and
the link. Never the notes, the debrief or the checklist.
"""

import re
from datetime import UTC, datetime

from careeros_api.applications import ApplicationJobOut
from careeros_api.interviews.review import end_of
from careeros_api.interviews.schemas import RoundOut

LABEL = {
    "vendor_screen": "Vendor screen",
    "prime_screen": "Prime vendor screen",
    "client_technical": "Client technical interview",
    "client_coding": "Client coding interview",
    "client_manager": "Client manager interview",
    "client_panel": "Client panel interview",
    "hr_final": "HR final interview",
    "other": "Interview",
}
FOLD = 75  # octets a line may hold before it is folded


def _text(value: str) -> str:
    """RFC 5545 section 3.3.11: escape the backslash, semicolon, comma and line breaks."""
    return re.sub(r"\r\n|\r|\n", r"\\n", re.sub(r"([\\;,])", r"\\\1", value))


def _fold(line: str) -> str:
    out, size = "", 0
    for char in line:
        width = len(char.encode())
        if size + width > FOLD:  # a continuation line starts with one space, which counts too
            out, size = out + "\r\n ", 1
        out, size = out + char, size + width
    return out


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def calendar_file(one: RoundOut, job: ApplicationJobOut) -> str:
    company = f" at {job.company_name}" if job.company_name else ""
    about = [f"{job.title}{company}", f"The other side's time zone: {one.other_tz}"]
    if one.with_whom:
        about.append(f"With: {one.with_whom}")
    props = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CareerOS//Interview//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{one.id}@careeros",  # the same round is the same event when it is added again
        f"DTSTAMP:{_utc(one.updated_at)}",
        f"SEQUENCE:{one.version - 1}",
        f"DTSTART:{_utc(one.starts_at)}",
        f"DTEND:{_utc(end_of(one))}",
        f"SUMMARY:{_text(f'{LABEL[one.round_type]}: {job.title}{company}')}",
        f"DESCRIPTION:{_text(chr(10).join(about))}",
    ]
    if one.location:
        props.append(f"LOCATION:{_text(one.location)}")
    if one.meeting_link:
        props.append(f"URL:{one.meeting_link}")  # a URI value: not text-escaped
    props += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(p) for p in props) + "\r\n"

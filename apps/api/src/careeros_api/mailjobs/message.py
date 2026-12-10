"""One mail as the mail reader hands it over, and a job read from it. Mail text is untrusted data:
it is cut to size, cleaned, and only ever read, never obeyed."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parseaddr
from typing import Any, Literal

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text, safe_text


@dataclass(frozen=True)
class Message:
    sender: str  # the From line: "Meera Shah <meera@example.com>"
    subject: str
    date: datetime  # the Date line; a date without a zone is read as UTC
    text: str = ""
    html: str = ""


@dataclass(frozen=True)
class MailJob:
    kind: Literal["vendor_requirement", "job_alert"]
    source: str  # "vendor", or the board that sent the alert: "linkedin", "indeed", ...
    job: RawJob
    facts: dict[str, Any]
    arrived_at: datetime  # when the mail arrived, in UTC
    company: str | None = None  # the employer or end client, only when the mail names one
    # An alert lists only title, company, place and link: "not enough data" until the page is read.
    alert_only: bool = False
    vendor_name: str | None = None
    vendor_email: str | None = None
    pay_text: str | None = None
    duration: str | None = None
    visa: str | None = None
    # The same requirement sent by several vendors has the same key.
    requirement_key: str | None = None
    # Other copies of the same opening share one of these, at any rate (vendor.opening_keys).
    opening_keys: tuple[str, ...] = ()


# A requirement mail is a few thousand characters; the fact rules read all of what is kept.
MAX_MAIL_TEXT = 50_000
_STYLE_OPEN = re.compile(r"<(style|script)\b", re.IGNORECASE)
_CELL_END = re.compile(r"</t[dh]\s*>", re.IGNORECASE)


def clean(value: str, limit: int) -> str:
    return safe_text(" ".join(value.split()))[:limit]


def sender_of(sender: str) -> tuple[str, str]:
    """(display name, lower-case address) of a From line."""
    name, address = parseaddr(sender[:300])
    return clean(name, 120), address.strip().casefold()[:254]


def arrived(msg: Message) -> datetime:
    date = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=UTC)
    return date.astimezone(UTC)


def body_text(msg: Message) -> str:
    """The plain text, or the HTML as text with table cells kept apart by " | "."""
    if msg.text.strip():
        return safe_text(msg.text[:MAX_MAIL_TEXT])
    page = _CELL_END.sub(" | ", drop_style_script(msg.html[:MAX_TEXT]))
    return safe_text(html_to_text(page)[:MAX_MAIL_TEXT])


def drop_style_script(text: str) -> str:
    """Remove closed <style> and <script> blocks in linear time: once one kind has no closing tag
    left, its later openers are skipped instead of searched to the end again.
    Ported from the old CareerOS careeros/inbox/intake.py."""
    out, pos, unclosed = [], 0, set()
    for start in _STYLE_OPEN.finditer(text):
        kind = start[1].casefold()
        if start.start() < pos or kind in unclosed:
            continue
        end = re.compile(rf"</{kind}\s*>", re.IGNORECASE).search(text, start.end())
        if not end:
            unclosed.add(kind)
            continue
        out.append(text[pos : start.start()] + " ")
        pos = end.end()
    return "".join(out) + text[pos:]

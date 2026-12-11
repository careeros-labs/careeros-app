"""Remote jobs from Remote OK's public API (remoteok.com/api; book jobs/sources.md "Remote boards").

One GET gives the newest remote jobs of many employers (about 100, a few days); ?tag=<tag> narrows
it to one tag. No key is needed. The first item is Remote OK's legal note, not a job.

Remote OK's terms ask for a link back to the job's Remote OK page and for Remote OK to be named as
the source, so the job link and Apply are both that page. The owner's rule (10 Dec 2026): show
these jobs, but never send their text to the AI; tailoring refuses NO_AI_SOURCES.

The list holds only a few days, so a stored job that drops out is not closed at once.
shortcut: it closes after MISSING_GRACE unseen, since Remote OK has no status call; ask the job's
own page instead if that proves too coarse.
"""

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    Reader,
    as_text,
    checked,
    link_on,
    load_json,
    money,
    rows_under,
)

NAME = "remoteok"
API = "https://remoteok.com/api"
HOSTS = ("remoteok.com", "www.remoteok.com")
MISSING_GRACE = timedelta(days=30)
# The sources whose job text the AI must never get (the owner's rule for Remote OK).
NO_AI_SOURCES = (NAME,)
MAX_COMPANY = 200
_TAG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_JOB_ID = re.compile(r"[0-9]{1,12}")
_LATEST = 10**11  # seconds; year 5138, anything bigger is a broken value


def tag_of(url: str) -> str:
    """The tag of a stored Remote OK board link ("" = the whole feed); anything else is refused."""
    parts = urlsplit(url.strip())
    tag = parse_qs(parts.query).get("tag", [""])[0]
    if f"{parts.scheme}://{parts.netloc}{parts.path}" != API or (tag and not _TAG.fullmatch(tag)):
        raise ValueError("Not a Remote OK jobs link: https://remoteok.com/api?tag=<tag>")
    return tag


def board_url(tag: str) -> str:
    return f"{API}?tag={tag}" if tag else API


def parse(body: bytes, tag: str) -> list[RawJob]:
    rows = rows_under(load_json(body), None)
    return checked([_job(row) for row in rows if "legal" not in row])


def _job(row: dict[str, Any]) -> RawJob:
    page = link_on(row.get("url"), *HOSTS) or ""
    job_id = as_text(row.get("id")) or ""
    return RawJob(
        source_job_id=job_id if _JOB_ID.fullmatch(job_id) else "",  # "" = dropped
        title=as_text(row.get("position")) or "",
        url=page,
        apply_url=page or None,  # Remote OK's terms: Apply goes through its own page
        text=html_to_text(as_text(row.get("description"))).strip()[:MAX_TEXT],
        locations=(where,) if (where := as_text(row.get("location"))) else (),
        workplace="remote",  # a remote-only job board
        employment=None,
        pay=_pay(row),
        posted_at=_from_seconds(row.get("epoch")),
        raw=row,
        company=(as_text(row.get("company")) or "")[:MAX_COMPANY] or None,
    )


def _pay(row: dict[str, Any]) -> Pay | None:
    """Remote OK gives a yearly USD range; 0 means not stated."""
    low, high = money(row.get("salary_min")), money(row.get("salary_max"))
    if low is None and high is None:
        return None
    words = " ".join(str(part) for part in (low, high, "USD", "year") if part is not None)
    return Pay(low, high, "USD", "year", words)


def _from_seconds(value: Any) -> datetime | None:
    """Remote OK sends the time as a number or a string of digits; anything else is None."""
    text = str(value) if isinstance(value, int | str) and not isinstance(value, bool) else ""
    seconds = int(text) if text.isdigit() and len(text) <= 12 else 0
    return datetime.fromtimestamp(seconds, UTC) if 0 < seconds < _LATEST else None


READER = Reader(NAME, "remoteok.com", board_url, parse, missing_grace=MISSING_GRACE)

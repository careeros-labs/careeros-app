"""Helpers for every reader. Board answers are untrusted: bad types become unknown, not crashes."""

import json
import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, safe_text
from careeros_api.platform.net.fetch import MAX_BYTES

MAX_PAY = Decimal(10_000_000)
MAX_LINK = 2_000  # characters; a longer job link is junk


class BadExtractionError(Exception):
    """The board answered, but not with what we expected. Nothing is saved from such a read."""


class BoardReadError(Exception):
    """The board answered with an error status, e.g. http_429."""

    def __init__(self, code: str, retry_after: timedelta | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


class ReadBudgetSpentError(Exception):
    """This read used all its requests or its time; a paged reader stops with what it has."""


@dataclass(frozen=True)
class BoardRead:
    postings: list[RawJob]
    seen_ids: tuple[str, ...] = ()  # stored jobs listed again but not re-read
    complete: bool = True  # False: part of the list was not read, so no job may be expired
    waiting: bool = False  # True: new jobs are left for the next read, so it should come soon
    no_job: tuple[str, ...] = ()  # pages read now that held no job (careers sites)


# (method, url, json body) -> the 200 answer's body; other answers raise BoardReadError.
Fetch = Callable[[str, str, dict[str, Any] | None], Awaitable[bytes]]
# (fetch, slug, ids already stored for this board, read time) -> what was read.
PagedRead = Callable[[Fetch, str, frozenset[str], datetime], Awaitable[BoardRead]]


@dataclass(frozen=True)
class Reader:
    name: str
    host: str
    api_url: Callable[[str], str]
    parse: Callable[[bytes, str], list[RawJob]]  # (the one answer, the board's slug)
    max_bytes: int = MAX_BYTES
    paged: PagedRead | None = None  # set when one GET cannot hold the board (Workday)
    reread_textless: bool = False  # stored jobs with no text are not "known", so read again
    same_host: bool = False  # a redirect to another site is refused (robots.txt covers one site)
    known_open_only: bool = False  # the paged reader is told only the stored jobs still open
    # A feed of only the newest jobs: a job missing from full reads closes after this long unseen.
    missing_grace: timedelta = timedelta(0)
    accept: str | None = None  # an Accept header the board insists on (Dice: 406 without it)
    read_every: timedelta | None = None  # its own read interval, over the board's tier


def load_json(body: bytes) -> Any:
    """Parses and cleans every string: Postgres refuses NUL bytes and broken surrogates."""
    try:
        data = json.loads(body, parse_constant=_refuse_constant)
    except ValueError as exc:
        raise BadExtractionError("not JSON") from exc
    return _clean(data)


def rows_under(data: Any, key: str | None) -> list[dict[str, Any]]:
    rows = data if key is None else data.get(key) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise BadExtractionError("no list of jobs")
    return [row for row in rows if isinstance(row, dict)]


def checked(jobs: Sequence[RawJob]) -> list[RawJob]:
    """Drops jobs with no id or no web link; refuses a read where most rows lost their title."""
    usable = [job for job in jobs if job.source_job_id and web_link(job.url)]
    if jobs and len(usable) * 2 < len(jobs):
        raise BadExtractionError("most jobs have no id or link")
    if usable and sum(1 for job in usable if not job.title) * 2 > len(usable):
        raise BadExtractionError("most jobs have no title")
    return [job for job in usable if job.title]


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_text(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, str | int):
        return None
    text = str(value).strip()
    return text or None


def web_link(value: Any) -> str | None:
    text = as_text(value)
    return text if text and text.lower().startswith(("https://", "http://")) else None


def link_on(value: Any, *hosts: str) -> str | None:
    """A plain https link on exactly one of hosts, or None. A job link that points away from the
    board's own site is not trusted."""
    link = web_link(value)
    if not link or len(link) > MAX_LINK or any(char <= " " or char == "\\" for char in link):
        return None
    try:
        parts = urlsplit(link)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    # The address is the bare host: no user, no port (not even an empty or default one).
    plain = parts.scheme.lower() == "https" and parts.netloc.lower() == host
    return link if host in hosts and plain else None


def positive_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def money(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and 0 < amount < MAX_PAY else None


def iso_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def period_from(text: str | None) -> str:
    words = (text or "").lower()
    for period in ("hour", "day", "week", "month", "year"):
        if period in words:
            return period
    return "unknown"


def text_list(value: Any) -> tuple[str, ...]:
    items = value if isinstance(value, list) else [value]
    return tuple(text for item in items if isinstance(item, str) and (text := item.strip()))


def _refuse_constant(name: str) -> None:
    """NaN and Infinity are not JSON; treat them as missing."""
    return None


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return safe_text(value[:MAX_TEXT])
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {str(_clean(key)): _clean(item) for key, item in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value

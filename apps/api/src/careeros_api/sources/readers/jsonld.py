"""Job postings that a careers page embeds as schema.org JSON-LD: a script block of type
application/ld+json with "@type": "JobPosting". Parsing only: no network. The page is untrusted,
so odd shapes become unknown values or are skipped, and the amount read is capped.
"""

from datetime import datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    BadExtractionError,
    as_dict,
    as_text,
    checked,
    iso_time,
    link_on,
    load_json,
    money,
    period_from,
)

MAX_SCRIPTS = 100
MAX_POSTINGS = 200
_MAX_DEPTH = 4  # lists and @graph inside each other; deeper is not a real careers page


class _Scripts(HTMLParser):
    """Collects the text of every JSON-LD script block."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[list[str]] = []
        self._inside = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        kind = (dict(attrs).get("type") or "").split(";")[0].strip().lower()
        # A script past the cap is not read at all, so its text never joins the last kept one.
        self._inside = tag == "script" and kind == "application/ld+json"
        self._inside = self._inside and len(self._pieces) < MAX_SCRIPTS
        if self._inside:
            self._pieces.append([])

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._inside = False

    def handle_data(self, data: str) -> None:
        # Pieces are joined once at the end: adding to one string each time is slow on big pages.
        if self._inside and self._pieces:
            self._pieces[-1].append(data)

    @property
    def blocks(self) -> list[str]:
        return ["".join(pieces) for pieces in self._pieces]


def parse_job_postings(html: bytes, page_url: str, now: datetime) -> list[RawJob]:
    """The page's current job postings; a posting past its validThrough date is left out."""
    reader = _Scripts()
    reader.feed(html.decode("utf-8", errors="replace"))
    reader.close()
    found: list[dict[str, Any]] = []
    for block in reader.blocks:
        try:
            data = load_json(block.encode())
        except BadExtractionError, RecursionError:
            continue
        _collect(data, found, 0)
    jobs = []
    for posting in found[:MAX_POSTINGS]:
        ends = iso_time(posting.get("validThrough"))
        if ends is not None and ends < now:
            continue
        jobs.append(_job(posting, page_url))
    try:
        return checked(jobs)
    except BadExtractionError:
        return []


def _collect(data: Any, found: list[dict[str, Any]], depth: int) -> None:
    if depth > _MAX_DEPTH or len(found) >= MAX_POSTINGS:
        return
    if isinstance(data, list):
        for item in data:
            _collect(item, found, depth + 1)
    elif isinstance(data, dict):
        kinds = data.get("@type")
        if "JobPosting" in (kinds if isinstance(kinds, list) else [kinds]):
            found.append(data)
        elif "@graph" in data:
            _collect(data["@graph"], found, depth + 1)


def _job(posting: dict[str, Any], page_url: str) -> RawJob:
    host = (urlsplit(page_url).hostname or "").lower()
    # A job link that points away from the page's own site is not trusted.
    url = link_on(posting.get("url"), host) or page_url
    remote = as_text(posting.get("jobLocationType")) == "TELECOMMUTE"
    return RawJob(
        source_job_id=_identifier(posting.get("identifier")) or url,
        title=as_text(posting.get("title")) or "",
        url=url,
        text=html_to_text(as_text(posting.get("description")))[:MAX_TEXT],
        locations=_places(posting.get("jobLocation")),
        # jobLocationType is a fixed code, not the posting's words: a value but no quote.
        workplace="Remote" if remote else None,
        employment=_words(posting.get("employmentType")),
        pay=_pay(posting.get("baseSalary")),
        posted_at=iso_time(posting.get("datePosted")),
        raw=posting,
    )


def _identifier(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    text = as_text(value)
    return text[:200] if text else None


def _words(value: Any) -> str | None:
    items = value if isinstance(value, list) else [value]
    words = [text for item in items if (text := as_text(item))]
    return ", ".join(words) or None


def _places(value: Any) -> tuple[str, ...]:
    out = []
    for place in value if isinstance(value, list) else [value]:
        address = as_dict(place).get("address")
        if isinstance(address, str):
            text = as_text(address)
        else:
            parts = as_dict(address)
            country = parts.get("addressCountry")
            country = as_dict(country).get("name") if isinstance(country, dict) else country
            pieces = (parts.get("addressLocality"), parts.get("addressRegion"), country)
            text = ", ".join(t for p in pieces if (t := as_text(p))) or None
        if text and text not in out:
            out.append(text[:200])
    return tuple(out)


def _pay(value: Any) -> Pay | None:
    salary = as_dict(value)
    amount = salary.get("value")
    if isinstance(amount, dict):
        low, high = money(amount.get("minValue")), money(amount.get("maxValue"))
        if low is None and high is None:
            low = high = money(amount.get("value"))
        unit = as_text(amount.get("unitText"))
    else:
        low = high = money(amount)
        unit = None
    if low is None and high is None:
        return None
    currency = as_text(salary.get("currency"))
    raw = f"{low or ''}-{high or ''} {currency or ''} {unit or ''}".strip()
    return Pay(low, high, currency, period_from(unit), raw[:200])

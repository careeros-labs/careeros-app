"""Remote jobs from Himalayas' public search API (himalayas.app/api), one narrow search per board.

The whole feed is over 100,000 jobs at 20 a page, too many to read without a key, so a board is
one search (a country and words), newest first: GET /jobs/api/search?...&sort=recent&page=N until
a page comes back empty. No key is needed.

Himalayas' API terms: Apply uses the job's applicationLink unchanged, the job links visibly to its
Himalayas page, the jobs stay in our own app, and expired jobs are removed. So the job's link is
its Himalayas page, a job past its expiry date is dropped, and a stored job that drops out of the
search is checked on its own page (/jobs/api/companies/<company>/jobs/<job>: 410 = closed).
"""

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    MAX_LINK,
    BadExtractionError,
    BoardRead,
    BoardReadError,
    Fetch,
    ReadBudgetSpentError,
    Reader,
    as_text,
    checked,
    link_on,
    load_json,
    money,
    period_from,
    rows_under,
    text_list,
    web_link,
)

NAME = "himalayas"
SEARCH = "https://himalayas.app/jobs/api/search"
MAX_PAGES = 10  # 20 a page, so the 200 newest jobs of a search
MAX_CHECKS = 50  # stored jobs checked one by one in a read
MAX_COMPANY = 200
_COUNTRY = re.compile(r"[A-Z]{2}")  # ISO alpha-2
_WORDS = re.compile(r"[A-Za-z0-9 +#./-]{1,80}")
_PART = r"[a-z0-9][a-z0-9-]{0,199}"
_PAGE = re.compile(rf"/companies/({_PART})/jobs/({_PART})")
_JOB_ID = re.compile(rf"{_PART}/{_PART}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_LATEST = 10**11  # seconds; year 5138, anything bigger is a broken value


def search_of(url: str) -> str:
    """The stored search of a board link: only country and words, in one order."""
    parts = urlsplit(url.strip())
    query = {key: values[0].strip() for key, values in parse_qs(parts.query).items()}
    country, words = query.get("country", ""), " ".join(query.get("q", "").split())
    if (
        f"{parts.scheme}://{parts.netloc}{parts.path}" != SEARCH
        or (country and not _COUNTRY.fullmatch(country))
        or (words and not _WORDS.fullmatch(words))
        or not (country or words)
    ):
        raise ValueError(
            "Not a Himalayas search link: https://himalayas.app/jobs/api/search?country=US&q=..."
        )
    return urlencode({key: value for key, value in (("country", country), ("q", words)) if value})


def board_url(search: str) -> str:
    return f"{SEARCH}?{search}"


async def read(fetch: Fetch, search: str, known: frozenset[str], now: datetime) -> BoardRead:
    found: list[RawJob] = []
    ids: set[str] = set()  # results can shift between pages: one job once
    expired: set[str] = set()  # the search says these ended: never kept open by their own page
    seen: tuple[str, ...] = ()
    complete = False
    try:
        for page in range(1, MAX_PAGES + 1):
            url = f"{SEARCH}?{search}&sort=recent&page={page}"
            rows = rows_under(load_json(await fetch("GET", url, None)), "jobs")
            if not rows:
                complete = True
                break
            expired |= {page_id for row in rows if (page_id := _expired_id(row, now))}
            for job in (_job(row, now) for row in rows):
                if job.source_job_id not in ids or not job.source_job_id:
                    ids.add(job.source_job_id)
                    found.append(job)
        if complete:
            seen, complete = await _still_open(fetch, known - ids - expired)
    except ReadBudgetSpentError:
        complete = False
    return BoardRead(checked(found), seen_ids=seen, complete=complete)


async def _still_open(fetch: Fetch, missing: frozenset[str]) -> tuple[tuple[str, ...], bool]:
    """(the missing jobs whose own page still answers, whether every missing job was checked)."""
    ids = sorted(job_id for job_id in missing if _JOB_ID.fullmatch(job_id))
    if len(ids) > MAX_CHECKS:
        return (), False
    open_: list[str] = []
    for job_id in ids:
        company, slug = job_id.split("/")
        try:
            await fetch(
                "GET", f"https://himalayas.app/jobs/api/companies/{company}/jobs/{slug}", None
            )
        except BoardReadError as exc:
            if exc.code in ("http_404", "http_410"):
                continue  # closed, or gone from the API
            return tuple(open_), False
        open_.append(job_id)
    return tuple(open_), True


def _page_id(page: str) -> str:
    """ "<company>/<job>" from a job's Himalayas page, or "" for any other link."""
    found = _PAGE.fullmatch(urlsplit(page).path) if page else None
    return f"{found[1]}/{found[2]}" if found else ""


def _gone(row: dict[str, Any], now: datetime) -> bool:
    expiry = _from_seconds(row.get("expiryDate"))
    return expiry is not None and expiry <= now


def _expired_id(row: dict[str, Any], now: datetime) -> str:
    """The id of a job the search itself shows as past its expiry date, else ""."""
    return _page_id(link_on(row.get("guid"), "himalayas.app") or "") if _gone(row, now) else ""


def _job(row: dict[str, Any], now: datetime) -> RawJob:
    page = link_on(row.get("guid"), "himalayas.app") or ""
    company = (as_text(row.get("companyName")) or "")[:MAX_COMPANY]
    job_id = _page_id(page) if company and not _gone(row, now) else ""  # "" = dropped
    apply = web_link(row.get("applicationLink"))
    return RawJob(
        source_job_id=job_id,
        title=as_text(row.get("title")) or "",
        url=page,
        apply_url=apply if apply and len(apply) <= MAX_LINK else None,
        text=html_to_text(as_text(row.get("description"))).strip()[:MAX_TEXT],
        locations=text_list(row.get("locationRestrictions")),
        workplace="remote",  # a remote-only job board
        employment=as_text(row.get("employmentType")),
        pay=_pay(row),
        posted_at=_from_seconds(row.get("pubDate")),  # Himalayas: when the job was last updated
        raw=row,
        company=company or None,
    )


def _pay(row: dict[str, Any]) -> Pay | None:
    low, high = money(row.get("minSalary")), money(row.get("maxSalary"))
    if low is None and high is None:
        return None
    currency = as_text(row.get("currency"))
    currency = currency if currency and _CURRENCY.fullmatch(currency) else None
    period = as_text(row.get("salaryPeriod"))
    words = " ".join(str(part) for part in (low, high, currency, period) if part is not None)
    return Pay(low, high, currency, _period(period), words)


def _period(text: str | None) -> str:
    return "year" if (text or "").lower() == "annual" else period_from(text)


def _from_seconds(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return datetime.fromtimestamp(value, UTC) if 0 < value < _LATEST else None


def _one_answer_is_not_enough(body: bytes, search: str) -> list[RawJob]:
    raise BadExtractionError("a Himalayas search is read page by page")


READER = Reader(
    NAME, "himalayas.app", board_url, _one_answer_is_not_enough, paged=read, known_open_only=True
)

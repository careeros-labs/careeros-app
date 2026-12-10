"""Remote jobs from Jobicy's public Jobs API (jobicy.com/jobs-rss-feed): one feed of many employers.

GET https://jobicy.com/api/jobs?count=100[&geo=<area>], then &cursor=<nextCursor> until it is null.
No key is needed. Jobicy's terms let a job-search product show its listings if Jobicy is credited
with a link and Apply goes to the Jobicy listing, so both links are the listing's own url.

The feed holds only the last 7 days, so a stored job that drops out may still be open. Before
such a job may expire, Jobicy's status check (/api/jobs/status?ids=, 100 ids a call) is asked.
"""

import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    BoardReadError,
    Fetch,
    ReadBudgetSpentError,
    Reader,
    as_dict,
    as_text,
    checked,
    iso_time,
    link_on,
    load_json,
    money,
    period_from,
    rows_under,
    text_list,
)

NAME = "jobicy"
API = "https://jobicy.com/api/jobs"
PAGE_SIZE = 100  # the most Jobicy gives in one page
MAX_PAGES = 10
STATUS_BATCH = 100  # the most ids one status check takes
MAX_STATUS = 10
MAX_COMPANY = 200  # characters; a longer employer name is junk
_GEO = re.compile(r"[a-z][a-z-]{0,39}")
_CURSOR = re.compile(r"[A-Za-z0-9_-]{1,1000}")
_JOB_ID = re.compile(r"[0-9]{1,12}")
_CURRENCY = re.compile(r"[A-Z]{3}")


def area(url: str) -> str:
    """The area filter of a stored Jobicy board link ("" = every area); anything else is refused."""
    parts = urlsplit(url.strip())
    geo = parse_qs(parts.query).get("geo", [""])[0]
    if f"{parts.scheme}://{parts.netloc}{parts.path}" != API or (geo and not _GEO.fullmatch(geo)):
        raise ValueError("Not a Jobicy jobs link: https://jobicy.com/api/jobs?geo=<area>")
    return geo


def board_url(geo: str) -> str:
    return f"{API}?geo={geo}" if geo else API


async def read(fetch: Fetch, geo: str, known: frozenset[str], now: datetime) -> BoardRead:
    found: list[RawJob] = []
    seen: tuple[str, ...] = ()
    complete = False
    cursor: str | None = None
    try:
        for _ in range(MAX_PAGES):
            data = load_json(await fetch("GET", _page_url(geo, cursor), None))
            found += [_job(row) for row in rows_under(data, "jobs")]
            cursor = as_text(as_dict(data).get("nextCursor"))
            if cursor is None:
                complete = True
                break
            if not _CURSOR.fullmatch(cursor):
                raise BadExtractionError("odd cursor")
        if complete:
            seen, complete = await _still_open(fetch, known - {job.source_job_id for job in found})
    except ReadBudgetSpentError:
        complete = False
    return BoardRead(checked(found), seen_ids=seen, complete=complete)


def _page_url(geo: str, cursor: str | None) -> str:
    url = f"{API}?count={PAGE_SIZE}"
    if geo:
        url += f"&geo={geo}"
    return f"{url}&cursor={quote(cursor, safe='')}" if cursor else url


async def _still_open(fetch: Fetch, missing: frozenset[str]) -> tuple[tuple[str, ...], bool]:
    """(the missing jobs Jobicy still calls active, whether every missing job was asked about)."""
    ids = sorted(job_id for job_id in missing if _JOB_ID.fullmatch(job_id))
    if len(ids) > STATUS_BATCH * MAX_STATUS:
        return (), False
    active: list[str] = []
    try:
        for start in range(0, len(ids), STATUS_BATCH):
            asked = ids[start : start + STATUS_BATCH]
            data = load_json(await fetch("GET", f"{API}/status?ids={','.join(asked)}", None))
            for row in rows_under(data, "jobs"):
                job_id = as_text(row.get("id"))
                if job_id in asked and row.get("status") == "active":
                    active.append(job_id)
    except BoardReadError, BadExtractionError:
        return tuple(active), False  # the new jobs are still worth keeping; nothing expires
    return tuple(active), True


def _job(row: dict[str, Any]) -> RawJob:
    job_id = as_text(row.get("id")) or ""
    url = link_on(row.get("url"), "jobicy.com") or ""
    company = (as_text(row.get("companyName")) or "")[:MAX_COMPANY]
    if not _JOB_ID.fullmatch(job_id) or not company:
        job_id = ""  # checked() drops it: never a job without its employer
    geo = as_text(row.get("jobGeo"))
    kinds = text_list(row.get("jobType"))
    return RawJob(
        source_job_id=job_id,
        title=as_text(row.get("jobTitle")) or "",
        url=url,
        apply_url=url or None,
        text=html_to_text(as_text(row.get("jobDescription"))).strip()[:MAX_TEXT],
        locations=(geo,) if geo else (),
        workplace="remote",  # a remote-only job board; jobGeo says where from
        employment=kinds[0] if kinds else None,
        pay=_pay(row),
        posted_at=iso_time(row.get("pubDate")),
        raw=row,
        company=company or None,
    )


def _pay(row: dict[str, Any]) -> Pay | None:
    low, high = money(row.get("salaryMin")), money(row.get("salaryMax"))
    if low is None and high is None:
        return None
    currency = as_text(row.get("salaryCurrency"))
    currency = currency if currency and _CURRENCY.fullmatch(currency) else None
    period = as_text(row.get("salaryPeriod"))
    words = " ".join(str(part) for part in (low, high, currency, period) if part is not None)
    return Pay(low, high, currency, period_from(period), words)


def _one_answer_is_not_enough(body: bytes, geo: str) -> list[RawJob]:
    raise BadExtractionError("Jobicy is read page by page")


READER = Reader(
    NAME, "jobicy.com", board_url, _one_answer_is_not_enough, paged=read, known_open_only=True
)

"""Workday career sites, through the JSON the careers page itself uses.

POST .../wday/cxs/<tenant>/<site>/jobs lists 20 jobs a page;
GET .../job/<path> gives one job's text.
Ported from the old app's Workday adapter (careeros/sources/adapters.py), without its search words
and remote filter: a board here is always read whole.
"""

import re
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from typing import Any

from careeros_api.jobs.schemas import RawJob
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
    load_json,
    positive_int,
    rows_under,
    text_list,
)

PAGE_SIZE = 20  # Workday's own page size
MAX_PAGES = 10  # 200 jobs a read, as in the old app
_HOST = re.compile(r"([a-z0-9][a-z0-9-]{0,62})\.(wd\d{1,3})\.myworkdayjobs\.com")
_SITE = re.compile(r"[A-Za-z0-9_-]{1,80}")
_LOCALE = re.compile(r"[a-z]{2}-[A-Z]{2}")
_JOB_PATH = re.compile(r"/job/[A-Za-z0-9._~%/-]{1,300}")
_POSTED = re.compile(r"posted\s+(today|yesterday|(\d{1,3})(\+?)\s+days?\s+ago)", re.IGNORECASE)


def slug_for(host: str, path: list[str]) -> str | None:
    """'acme.wd5.myworkdayjobs.com', ['en-US', 'External', ...] -> 'acme/wd5/External'."""
    found = _HOST.fullmatch(host)
    if path and _LOCALE.fullmatch(path[0]):
        path = path[1:]
    if not found or not path or not _SITE.fullmatch(path[0]):
        return None
    return f"{found[1]}/{found[2]}/{path[0]}"


def board_url(slug: str) -> str:
    tenant, data_centre, site = slug.split("/")
    return f"https://{tenant}.{data_centre}.myworkdayjobs.com/{site}"


def api_url(slug: str) -> str:
    tenant, data_centre, site = slug.split("/")
    return f"https://{tenant}.{data_centre}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"


def posted_on(text: Any, now: datetime) -> datetime | None:
    """'Posted 3 Days Ago' -> the read day minus 3 (Workday counts in its own time zone: +/- a day).
    'Posted 30+ Days Ago' could be any older day, so it is no date."""
    found = _POSTED.search(text) if isinstance(text, str) else None
    if not found:
        return None
    word = found[1].lower()
    days = 0 if word == "today" else 1 if word == "yesterday" else int(found[2])
    if found[3] or days >= 30:
        return None
    return datetime.combine(now.astimezone(UTC).date() - timedelta(days=days), time(), UTC)


async def read(fetch: Fetch, slug: str, known: frozenset[str], now: datetime) -> BoardRead:
    """Every list page, then one detail request per job not stored yet, while the budget lasts."""
    listed, complete = await _list(fetch, slug, now)
    seen = tuple(job.source_job_id for job in listed if job.source_job_id in known)
    postings: list[RawJob] = []
    waiting = False
    base, api = board_url(slug), api_url(slug).removesuffix("/jobs")
    try:
        for job in listed:
            if job.source_job_id in known:
                continue
            try:
                body = await fetch("GET", api + job.url.removeprefix(base), None)
            except BoardReadError as exc:
                if exc.code == "http_404":  # closed between the list and its detail
                    continue
                raise
            postings.append(_with_detail(job, load_json(body)))
    except ReadBudgetSpentError:
        # New jobs not read yet wait for the next read, which comes soon while reads still
        # bring jobs; the list itself was read.
        waiting = bool(postings)
    return BoardRead(postings, seen, complete, waiting=waiting)


async def _list(fetch: Fetch, slug: str, now: datetime) -> tuple[list[RawJob], bool]:
    """The listed jobs, and whether the whole list was read without the list moving."""
    found: list[RawJob] = []
    ids: set[str] = set()
    done = total = 0
    complete = shifted = False
    try:
        for _ in range(MAX_PAGES):
            ask = {"limit": PAGE_SIZE, "offset": done, "searchText": "", "appliedFacets": {}}
            data = as_dict(load_json(await fetch("POST", api_url(slug), ask)))
            page = rows_under(data, "jobPostings")
            count = len(data["jobPostings"])  # every row moves the offset, also a skipped one
            if done == 0:
                total = positive_int(data.get("total"))  # Workday sends it on the first page only
            if not count:
                if done == 0 and total:
                    raise BadExtractionError("empty first page")
                complete = done == 0  # an empty board; an empty page mid-list is a cut list
                break
            done += count
            for row in page:
                job = _listed(row, slug, now)
                if job.source_job_id and job.source_job_id in ids:
                    shifted = True  # big tenants re-order the list between page reads
                    continue
                ids.add(job.source_job_id)
                found.append(job)
            if not (done < total if total else count >= PAGE_SIZE):
                complete = True
                break
    except ReadBudgetSpentError:
        complete = False
    return checked(found), complete and not shifted


def _listed(row: dict[str, Any], slug: str, now: datetime) -> RawJob:
    path = as_text(row.get("externalPath")) or ""
    if not _JOB_PATH.fullmatch(path) or ".." in path:
        path = ""  # no link we can trust: checked() drops it
    tenant, _, site = slug.split("/")
    url = board_url(slug) + path if path else ""
    return RawJob(
        source_job_id=f"{tenant}/{site}/{path.removeprefix('/job/')}" if path else "",
        title=as_text(row.get("title")) or "",
        url=url,
        apply_url=url or None,
        text="",
        locations=text_list(row.get("locationsText")),
        posted_at=posted_on(row.get("postedOn"), now),
        raw=row,
    )


def _with_detail(job: RawJob, data: Any) -> RawJob:
    info = as_dict(as_dict(data).get("jobPostingInfo"))
    return replace(
        job,
        text=html_to_text(as_text(info.get("jobDescription")))[:MAX_TEXT],
        locations=job.locations or text_list(info.get("location")),
        employment=as_text(info.get("timeType")),
        posted_at=iso_time(info.get("startDate")) or job.posted_at,
        raw=job.raw | {"detail": info},
    )


def _one_answer_is_not_enough(body: bytes, slug: str) -> list[RawJob]:
    raise BadExtractionError("Workday is read page by page")


READER = Reader("workday", "myworkdayjobs.com", api_url, _one_answer_is_not_enough, paged=read)

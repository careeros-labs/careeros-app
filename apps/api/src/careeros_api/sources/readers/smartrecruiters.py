"""SmartRecruiters companies, through the public Posting API, 100 jobs a page by offset.

The list has no job text, so each job not stored yet gets one more GET of its posting, whose
jobAd sections hold the text. The list's "ref" is an API address, so each job links to its page at
jobs.smartrecruiters.com/<company>/<id>. Ported from the old app's SmartRecruiters adapter.
"""

import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx2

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

PAGE_SIZE = 100  # the API's largest page
MAX_PAGES = 10  # 1,000 jobs a read; a bigger board is read in part and expires nothing
_ID = re.compile(r"[A-Za-z0-9-]{1,100}")  # it goes into the job's link and its detail address
SECTIONS = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")


def api_url(slug: str, offset: int = 0) -> str:
    company = quote(slug, safe="")
    return f"https://api.smartrecruiters.com/v1/companies/{company}/postings?offset={offset}&limit={PAGE_SIZE}"


def detail_url(slug: str, job_id: str) -> str:
    """job_id is a checked id (letters, digits, dashes), so it cannot change the address."""
    return f"https://api.smartrecruiters.com/v1/companies/{quote(slug, safe='')}/postings/{job_id}"


async def read(fetch: Fetch, slug: str, known: frozenset[str], now: datetime) -> BoardRead:
    """Every list page, then one detail request per job not in known, newest first, while the
    budget lasts. known holds the stored jobs that have text: they are only marked seen, so their
    text is never wiped; a job stored without text is read again.

    A job whose detail the budget did not reach is kept with no text and asked for on a later
    read; only a cut list makes the read not complete.
    """
    listed, complete = await _list(fetch, slug)
    seen = tuple(job.source_job_id for job in listed if job.source_job_id in known)
    # Newest first: fresh jobs matter most, and an old job whose posting has no text at all
    # cannot keep taking the budget from them. Undated jobs go last.
    new = sorted(
        (job for job in listed if job.source_job_id not in known),
        key=lambda job: job.posted_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    texts: dict[str, str] = {}
    closed: set[str] = set()
    waiting = False
    try:
        for job in new:
            try:
                texts[job.source_job_id] = _text(
                    await fetch("GET", detail_url(slug, job.source_job_id), None)
                )
            except BoardReadError as exc:
                if exc.code in ("http_429", "http_503"):
                    raise  # the site asked us to slow down: the board's wait rule applies
                if exc.code == "http_404":
                    closed.add(job.source_job_id)  # closed between the list and its detail
                # Any other error keeps the job with no text, asked for again on the next read:
                # one broken posting must not fail every read and pause the whole board.
            except httpx2.TransportError:
                pass
    except ReadBudgetSpentError:
        # shortcut: a posting that truly has no text is asked for again on every read (within
        # the budget, after newer jobs); remember "asked, no text" if that wastes requests.
        waiting = bool(texts)  # come back soon only while reads still bring texts
    postings = [
        replace(job, text=texts.get(job.source_job_id, ""))
        for job in new
        if job.source_job_id not in closed
    ]
    return BoardRead(postings, seen, complete, waiting=waiting)


def _text(body: bytes) -> str:
    """The posting's sections as plain text; an answer we cannot read gives no text."""
    try:
        data = load_json(body)
    except BadExtractionError:
        return ""
    sections = as_dict(as_dict(as_dict(data).get("jobAd")).get("sections"))
    parts = []
    for key in SECTIONS:
        section = as_dict(sections.get(key))
        text = html_to_text(as_text(section.get("text")))
        if text:
            title = as_text(section.get("title"))
            parts.append(f"{title}\n{text}" if title else text)
    return "\n\n".join(parts)[:MAX_TEXT]


async def _list(fetch: Fetch, slug: str) -> tuple[list[RawJob], bool]:
    """Pages until the stated total; a cut, moving or capped list is read but not complete."""
    found: list[RawJob] = []
    ids: set[str] = set()
    done = 0
    totals: set[int] = set()  # more than one: jobs came or went while we read, so one may be missed
    complete = shifted = False
    try:
        for _ in range(MAX_PAGES):
            data = as_dict(load_json(await fetch("GET", api_url(slug, done), None)))
            page = rows_under(data, "content")
            count = len(data["content"])  # every row moves the offset, also a skipped one
            # More rows than we asked for: the offsets no longer mean what we think, so trust none.
            if count > PAGE_SIZE:
                raise BadExtractionError("a page larger than asked for")
            total = positive_int(data.get("totalFound"))
            totals.add(total)
            if not count:
                if done == 0 and total:
                    raise BadExtractionError("empty first page")
                complete = done == 0  # an empty board; an empty page mid-list is a cut list
                break
            done += count
            for row in page:
                job = _job(row, slug)
                if job.source_job_id and job.source_job_id in ids:
                    shifted = True
                    continue
                ids.add(job.source_job_id)
                found.append(job)
            if not (done < total if total else count >= PAGE_SIZE):
                complete = True
                break
    except ReadBudgetSpentError:
        complete = False
    return checked(found), complete and not shifted and len(totals) < 2


def _job(row: dict[str, Any], slug: str) -> RawJob:
    job_id = as_text(row.get("id")) or ""
    job_id = job_id if _ID.fullmatch(job_id) else ""
    place = as_dict(row.get("location"))
    where = ", ".join(text_list([place.get("city"), place.get("region")]))
    url = f"https://jobs.smartrecruiters.com/{quote(slug, safe='')}/{job_id}" if job_id else ""
    return RawJob(
        source_job_id=job_id,
        title=as_text(row.get("name")) or "",
        url=url,
        apply_url=url or None,
        text="",
        locations=(where,) if where else (),
        # remote is a yes/no flag, not words from the posting, so it gives no quote.
        workplace="Remote" if place.get("remote") is True else None,
        employment=as_text(as_dict(row.get("typeOfEmployment")).get("label")),
        posted_at=iso_time(row.get("releasedDate")),
        raw=row,
    )


def _one_answer_is_not_enough(body: bytes, slug: str) -> list[RawJob]:
    raise BadExtractionError("SmartRecruiters is read page by page")


READER = Reader(
    "smartrecruiters",
    "api.smartrecruiters.com",
    api_url,
    _one_answer_is_not_enough,
    paged=read,
    reread_textless=True,
)

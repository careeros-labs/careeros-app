"""SmartRecruiters companies, through the public Posting API, 100 jobs a page by offset.

The list has no job text and its "ref" is an API address, so each job links to its page at
jobs.smartrecruiters.com/<company>/<id>. Ported from the old app's SmartRecruiters adapter.
"""

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote

from careeros_api.jobs.schemas import RawJob
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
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
_ID = re.compile(r"[A-Za-z0-9-]{1,100}")  # it goes into the job's link


def api_url(slug: str, offset: int = 0) -> str:
    company = quote(slug, safe="")
    return f"https://api.smartrecruiters.com/v1/companies/{company}/postings?offset={offset}&limit={PAGE_SIZE}"


async def read(fetch: Fetch, slug: str, known: frozenset[str], now: datetime) -> BoardRead:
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
    return BoardRead(checked(found), (), complete and not shifted and len(totals) < 2)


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
    "smartrecruiters", "api.smartrecruiters.com", api_url, _one_answer_is_not_enough, paged=read
)

"""Breezy HR job boards (<company>.breezy.hr). The board's /json list names every open job but
gives no text, so each job we have not stored is read from its own page, whose schema.org
JobPosting holds the text. robots.txt allows both (checked 10 Dec). Answers are untrusted data."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx2

from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.errors import AppError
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
    rows_under,
)
from careeros_api.sources.readers.jsonld import parse_job_postings

DOMAIN = ".breezy.hr"
_COMPANY = re.compile(
    r"(?!(?:www|app|api|help|developer|marketplace)\.)([a-z0-9][a-z0-9-]{0,62})\.breezy\.hr"
)
# They go into the job's page address, which we build ourselves.
_ID = re.compile(r"[A-Za-z0-9]{1,40}")
_FRIENDLY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,199}")


def slug_for(host: str) -> str | None:
    """'kestrel.breezy.hr' -> 'kestrel'; Breezy's own sites are no company."""
    found = _COMPANY.fullmatch(host)
    return found[1] if found else None


def board_url(slug: str) -> str:
    return f"https://{slug}{DOMAIN}"


def api_url(slug: str) -> str:
    return f"https://{slug}{DOMAIN}/json"


async def read(fetch: Fetch, slug: str, known: frozenset[str], now: datetime) -> BoardRead:
    """The list, then one page per job not in known, newest first, while the budget lasts. known
    holds stored jobs that have text: they are only marked seen. A job whose page the budget did
    not reach, or whose page has no posting, is kept with no text and asked for again later."""
    listed = checked(
        [
            _job(row, slug)
            for row in rows_under(load_json(await fetch("GET", api_url(slug), None)), None)
        ]
    )
    seen = tuple(job.source_job_id for job in listed if job.source_job_id in known)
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
                found = parse_job_postings(await fetch("GET", job.url, None), job.url, now)
            except BoardReadError as exc:
                if exc.code in ("http_429", "http_503"):
                    raise  # the site asked us to slow down: the board's wait rule applies
                if exc.code in ("http_404", "http_410"):
                    closed.add(job.source_job_id)  # closed between the list and its page
                continue  # any other error: keep the job with no text, ask again next read
            except httpx2.TransportError, AppError:
                # A reset, or a page the safe fetcher refuses (too big, an address we never
                # ask): that one job waits, the rest of the board is still read.
                continue
            if found:
                texts[job.source_job_id] = found[0].text
    except ReadBudgetSpentError:
        waiting = bool(texts)  # come back soon only while reads still bring texts
    postings = [
        replace(job, text=texts.get(job.source_job_id, ""))
        for job in new
        if job.source_job_id not in closed
    ]
    return BoardRead(postings, seen, complete=True, waiting=waiting)


def _job(row: dict[str, Any], slug: str) -> RawJob:
    job_id = as_text(row.get("id")) or ""
    friendly = as_text(row.get("friendly_id")) or ""
    good = _ID.fullmatch(job_id) and _FRIENDLY_ID.fullmatch(friendly)
    url = f"{board_url(slug)}/p/{friendly}" if good else ""
    place = as_dict(row.get("location"))
    where = as_text(place.get("name"))
    return RawJob(
        source_job_id=job_id if good else "",
        title=as_text(row.get("name")) or "",
        url=url,
        apply_url=url or None,
        text="",
        locations=(where,) if where else (),
        # is_remote is a yes/no flag, not words from the posting, so it gives no quote.
        workplace="Remote" if place.get("is_remote") is True else None,
        employment=as_text(as_dict(row.get("type")).get("name")),
        posted_at=iso_time(row.get("published_date")),
        raw=row,
    )


def _one_answer_is_not_enough(body: bytes, slug: str) -> list[RawJob]:
    raise BadExtractionError("Breezy is read as a list and then each new job's page")


READER = Reader(
    "breezy",
    "breezy.hr",
    api_url,
    _one_answer_is_not_enough,
    paged=read,
    reread_textless=True,
    same_host=True,
)

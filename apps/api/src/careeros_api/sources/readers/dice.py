"""Jobs from Dice through its official MCP server (CO-SRC-07; book jobs/sources.md 7.5): the legal
door the book names first for Dice, no sign-in, contract and third-party filters.

A board is one stored search: a keyword, Dice employment types and workplace types. Each read asks
search_jobs newest first, 100 a page (POST https://mcp.dice.com/mcp, JSON-RPC tools/call). Dice
answers with a server-sent event and refuses (406) a request that does not accept one, so this
reader sends its own Accept header. A search gives only each job's summary; the full text
(get_job_details) is for when a person opens the job (book 7.5), so the summary is the text here.

The book: no commercial-use terms found; ask Dice in writing before any outside user. A search is
a list of the newest jobs, so a job that drops out closes after MISSING_GRACE unseen.
"""

import re
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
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
    link_on,
    load_json,
    text_list,
)

NAME = "dice"
MCP = "https://mcp.dice.com/mcp"
ACCEPT = "application/json, text/event-stream"
MISSING_GRACE = timedelta(days=30)
# Owner, 10 Dec 2026: contract work first. A search with no type reads contract and third-party
# (C2C through a vendor) jobs, every 2 hours whatever the board's tier; Dice answers 429 when busy.
CONTRACT_TYPES = ("CONTRACTS", "THIRD_PARTY")
READ_EVERY = timedelta(hours=2)
PAGE_SIZE = 100  # the most Dice gives in one page
MAX_PAGES = 5  # the 500 newest jobs of a search
MAX_COMPANY = 200
TYPES = ("FULLTIME", "CONTRACTS", "PARTTIME", "THIRD_PARTY", "INTERNSHIP")
PLACES = ("Remote", "On-Site", "Hybrid")
_WORKPLACE = {"Remote": "remote", "On-Site": "onsite", "Hybrid": "hybrid"}
_WORDS = re.compile(r"[A-Za-z0-9 +#./-]{1,80}")
_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def search_of(url: str) -> str:
    """The stored search of a board link, in one order; anything else is refused."""
    parts = urlsplit(url.strip())
    query = {key: values[0].strip() for key, values in parse_qs(parts.query).items()}
    words = " ".join(query.get("q", "").split())
    kinds = [kind for kind in query.get("types", "").split(",") if kind] or list(CONTRACT_TYPES)
    places = [place for place in query.get("where", "").split(",") if place]
    if (
        f"{parts.scheme}://{parts.netloc}{parts.path}" != MCP
        or not _WORDS.fullmatch(words)
        or not set(kinds) <= set(TYPES)
        or not set(places) <= set(PLACES)
    ):
        raise ValueError(
            "Not a Dice search link: https://mcp.dice.com/mcp?q=python&types=CONTRACTS&where=Remote"
        )
    stored = {"q": words, "types": ",".join(kinds), "where": ",".join(places)}
    return urlencode({key: value for key, value in stored.items() if value}, safe=",")


def board_url(search: str) -> str:
    return f"{MCP}?{search}"


async def read(fetch: Fetch, search: str, known: frozenset[str], now: datetime) -> BoardRead:
    asked = _arguments(search)
    found: list[RawJob] = []
    ids: set[str] = set()
    complete = False
    try:
        for page in range(1, MAX_PAGES + 1):
            body = {
                "jsonrpc": "2.0",
                "id": page,
                "method": "tools/call",
                "params": {"name": "search_jobs", "arguments": asked | {"page_number": page}},
            }
            rows, pages = _rows(await fetch("POST", MCP, body))
            for job in map(_job, rows):
                # Newest first: a job posted mid-read pushes one onto the next page; keep it once.
                if job.source_job_id not in ids or not job.source_job_id:
                    ids.add(job.source_job_id)
                    found.append(job)
            if page >= pages or not rows:
                break
        # The newest 500 of a bigger search count as the whole list: MISSING_GRACE covers the rest.
        complete = True
    except ReadBudgetSpentError:
        complete = False
    return BoardRead(checked(found), complete=complete)


def _arguments(search: str) -> dict[str, Any]:
    query = {key: values[0] for key, values in parse_qs(search).items()}
    asked: dict[str, Any] = {"keyword": query["q"]}
    if query.get("types"):
        asked["employment_types"] = query["types"].split(",")
    if query.get("where"):
        asked["workplace_types"] = query["where"].split(",")
    return asked | {"sort": "datePosted", "jobs_per_page": PAGE_SIZE}


def _rows(body: bytes) -> tuple[list[dict[str, Any]], int]:
    """The jobs and the page count from Dice's event answer ("data: <JSON-RPC message>")."""
    lines = [
        line[5:] for line in body.decode("utf-8", "replace").splitlines() if line[:5] == "data:"
    ]
    if not lines:
        raise BadExtractionError("no event data")
    result = as_dict(as_dict(load_json(lines[-1].encode())).get("result"))
    if result.get("isError") is not False:
        raise BadExtractionError("Dice answered with an error")
    found = as_dict(result.get("structuredContent"))
    rows = found.get("data")
    if not isinstance(rows, list):
        raise BadExtractionError("no list of jobs")
    pages = as_dict(found.get("metadata")).get("totalPages")
    total = pages if isinstance(pages, int) and not isinstance(pages, bool) else 1
    return [row for row in rows if isinstance(row, dict)], total


def _job(row: dict[str, Any]) -> RawJob:
    guid = as_text(row.get("guid")) or ""
    page = link_on(row.get("detailsPageUrl"), "www.dice.com", "dice.com") or ""
    page = page.split("?", 1)[0].split("#", 1)[0]  # the tracking query is not part of the link
    summary = html_to_text(as_text(row.get("summary"))).strip()
    pay = as_text(row.get("salary"))
    places = [
        _WORKPLACE[kind] for kind in text_list(row.get("workplaceTypes")) if kind in _WORKPLACE
    ]
    where = as_text(as_dict(row.get("jobLocation")).get("displayName"))
    return RawJob(
        source_job_id=guid if _GUID.fullmatch(guid) and page.endswith(guid) else "",  # "" = dropped
        title=as_text(row.get("title")) or "",
        url=page,
        apply_url=page or None,  # Apply is on Dice (its Easy Apply, or the employer's link there)
        text="\n".join(part for part in (summary, f"Pay: {pay}" if pay else "") if part)[:MAX_TEXT],
        locations=(where,) if where else (),
        workplace=places[0] if len(places) == 1 else None,
        employment=as_text(row.get("employmentType")),
        pay=None,  # Dice's salary is free text ("$65 - $70/hr", "55+"): the text rules read it
        posted_at=iso_time(row.get("postedDate")),
        raw=row,
        company=(as_text(row.get("companyName")) or "")[:MAX_COMPANY] or None,
    )


def _one_answer_is_not_enough(body: bytes, search: str) -> list[RawJob]:
    raise BadExtractionError("a Dice search is read page by page")


READER = Reader(
    NAME,
    "mcp.dice.com",
    board_url,
    _one_answer_is_not_enough,
    paged=read,
    missing_grace=MISSING_GRACE,
    accept=ACCEPT,
    read_every=READ_EVERY,
)

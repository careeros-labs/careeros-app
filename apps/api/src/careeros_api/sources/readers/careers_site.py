"""A company's own careers site, for companies not on a supported ATS.

The board is the site's https root. Each read takes robots.txt, then the sitemaps it lists (or
/sitemap.xml), keeps the job-looking pages robots.txt allows, and reads a few pages not stored yet
for their schema.org JobPosting. A job's id is its page address, so a page is read once; later
reads only see it listed again.
"""

import ipaddress
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import anyio

from careeros_api.jobs.schemas import RawJob
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardRead,
    BoardReadError,
    Fetch,
    ReadBudgetSpentError,
    Reader,
)
from careeros_api.sources.readers.jsonld import parse_job_postings
from careeros_api.sources.readers.sitemaps import (
    MAX_LOCATIONS,
    Robots,
    parse_robots,
    parse_sitemap,
)

NAME = "careers_site"
MAX_SITEMAPS = 5  # files per read, child sitemaps included
MAX_NEW_PAGES = 20  # the rest wait for the next read
# A page under a jobs-like folder, not the folder itself: /jobs/123, /careers/data-engineer.
_JOB_PATH = re.compile(
    r"/(jobs?|careers?|positions?|openings?|vacanc[a-z]*|requisitions?)/[^/?#]+", re.I
)
_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_GONE = ("http_404", "http_410")
_SKIPPED = (*_GONE, "redirect_off_site")  # a job page that moved to an ATS is not ours to read
MAX_CRAWL_DELAY = 30.0  # seconds; a site asking for more is not read
_wait: Callable[[float], Awaitable[None]] = anyio.sleep


def site_root(url: str) -> str:
    """https://host of a public careers site; anything else is refused."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    labels = host.split(".")
    if (
        parts.scheme.lower() != "https"
        or parts.netloc.lower() != host
        or len(labels) < 2
        or not all(_LABEL.fullmatch(label) for label in labels)
        or _is_ip(host)
    ):
        raise ValueError("Not a public https careers site")
    return f"https://{host}"


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


async def read(fetch: Fetch, root: str, known: frozenset[str], now: datetime) -> BoardRead:
    robots = await _robots(fetch, root)
    if robots.delay() > MAX_CRAWL_DELAY:
        raise BoardReadError("crawl_delay")
    fetch = _slowed(fetch, robots.delay())
    pages, walked_all = await _job_pages(fetch, root, robots)
    if not pages:
        raise BadExtractionError("no job pages in the sitemaps")
    seen = tuple(page for page in pages if page in known)
    new = [page for page in pages if page not in known]
    postings: list[RawJob] = []
    read_all = len(new) <= MAX_NEW_PAGES
    try:
        for page in new[:MAX_NEW_PAGES]:
            try:
                body = await fetch("GET", page, None)
            except BoardReadError as exc:
                if exc.code in _SKIPPED:  # closed since the sitemap was written, or moved away
                    continue
                raise
            found = parse_job_postings(body, page, now)
            if found:  # a page without a posting is a list or a closed job
                postings.append(replace(found[0], source_job_id=page, url=page))
    except ReadBudgetSpentError:
        read_all = False
    return BoardRead(postings, seen, complete=walked_all and read_all)


def _slowed(fetch: Fetch, seconds: float) -> Fetch:
    """Waits the site's Crawl-delay before each request (on top of the read's own pause)."""
    if not seconds:
        return fetch

    async def slowed(method: str, url: str, body: dict[str, Any] | None) -> bytes:
        await _wait(seconds)
        return await fetch(method, url, body)

    return slowed


async def _robots(fetch: Fetch, root: str) -> Robots:
    try:
        return parse_robots(await fetch("GET", f"{root}/robots.txt", None), root)
    except BoardReadError as exc:
        # No file means no rules. A refused or failing one is not "allowed": try again later.
        if exc.code in _GONE:
            return Robots.missing()
        raise


async def _job_pages(fetch: Fetch, root: str, robots: Robots) -> tuple[list[str], bool]:
    """Allowed job pages from the sitemaps, and whether every sitemap was read whole."""
    waiting = list(robots.sitemaps or (f"{root}/sitemap.xml",))
    done: set[str] = set()
    pages: dict[str, None] = {}
    whole = True
    while waiting and len(done) < MAX_SITEMAPS:
        sitemap = waiting.pop(0)
        if sitemap in done:
            continue
        done.add(sitemap)
        if not robots.allows(sitemap):
            continue
        try:
            body = await fetch("GET", sitemap, None)
        except BoardReadError as exc:
            if exc.code in _GONE:
                continue
            raise
        found, children = parse_sitemap(body, root)
        whole = whole and len(found) + len(children) < MAX_LOCATIONS
        waiting.extend(child for child in children if child not in done)
        for page in found:
            if _JOB_PATH.search(urlsplit(page).path) and robots.allows(page):
                pages[page] = None
    return list(pages), whole and not [s for s in waiting if s not in done]


def _one_answer_is_not_enough(body: bytes, root: str) -> list[RawJob]:
    raise BadExtractionError("a careers site is read page by page")


READER = Reader(NAME, "", lambda root: root, _one_answer_is_not_enough, paged=read, same_host=True)

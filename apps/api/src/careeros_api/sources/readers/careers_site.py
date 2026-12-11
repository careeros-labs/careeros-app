"""A company's own careers site, for companies not on a supported ATS.

The board is the site's https root. Each read takes robots.txt, then the sitemaps it lists (or
/sitemap.xml), keeps the job-looking pages robots.txt allows, and reads a few pages not stored yet
for their schema.org JobPosting. A job's id is its page address, so a stored page is read again
only when its sitemap <lastmod> says it changed after the board's last good read.
"""

import ipaddress
import re
from dataclasses import replace
from datetime import datetime
from urllib.parse import urlsplit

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
from careeros_api.sources.readers.page_text import posting_from_text
from careeros_api.sources.readers.sitemaps import (
    MAX_LOCATIONS,
    MAX_UNPACKED,
    Robots,
    parse_lastmods,
    parse_robots,
    parse_sitemap,
    unpack,
)

NAME = "careers_site"
# The same site, where a page with no JobPosting data block may be read as plain text
# (page_text.py). Chosen per board by an operator, after a dry run; never switched on by itself.
TEXT_NAME = "careers_page_text"
SITE_READERS = (NAME, TEXT_NAME)
MAX_SITEMAPS = 5  # files per read, child sitemaps included
MAX_NEW_PAGES = 20  # the rest wait for the next read
MAX_REREADS = 5  # changed pages read again per read, after the new ones and within the same 20
# A page under a jobs-like folder, not the folder itself: /jobs/123, /careers/data-engineer.
_JOB_PATH = re.compile(
    r"/(jobs?|careers?|positions?|openings?|vacanc[a-z]*|requisitions?)/[^/?#]+", re.I
)
_LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_GONE = ("http_404", "http_410")
_SKIPPED = (*_GONE, "redirect_off_site")  # a job page that moved to an ATS is not ours to read
MAX_CRAWL_DELAY = 30.0  # seconds; a site asking for more is not read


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


async def read(
    fetch: Fetch,
    root: str,
    known: frozenset[str],
    now: datetime,
    since: datetime | None = None,
    skip: frozenset[str] = frozenset(),
    page_text: bool = False,
    listed: Fetch | None = None,
) -> BoardRead:
    """since: the board's last good read; a stored page changed after it is read again.
    skip: pages that lately held no job; they are not read, so they cannot hide the jobs.
    page_text: a page with no JobPosting data block may still be a job read as plain text.
    listed: asks for the sitemaps robots.txt names, and may follow a redirect to another site."""
    robots = await _robots(fetch, root)
    if robots.delay() > MAX_CRAWL_DELAY:
        raise BoardReadError("crawl_delay")
    pages, changed_at, walked_all = await _job_pages(fetch, listed or fetch, root, robots)
    if not pages:
        raise BadExtractionError("no job pages in the sitemaps")
    seen = tuple(page for page in pages if page in known)
    new = [page for page in pages if page not in known and page not in skip]
    room = max(0, min(MAX_REREADS, MAX_NEW_PAGES - len(new)))
    again = _changed(seen, changed_at, since)[:room]
    postings: list[RawJob] = []
    no_job: list[str] = []
    read_all = len(new) <= MAX_NEW_PAGES
    try:
        for page in new[:MAX_NEW_PAGES] + again:
            try:
                body = await fetch("GET", page, None)
            except BoardReadError as exc:
                if exc.code in _SKIPPED:  # closed since the sitemap was written, or moved away
                    if page not in known:
                        no_job.append(page)
                    continue
                raise
            if job := _job_on(body, page, now, page_text):
                postings.append(job)
            elif page not in known:  # a list, a team page or a closed job
                no_job.append(page)
    except ReadBudgetSpentError:
        read_all = False
    # Hurry back only while reads still learn something (a job, or a page to skip from now on).
    waiting = not read_all and bool(postings or no_job)
    return BoardRead(
        postings, seen, complete=walked_all and read_all, waiting=waiting, no_job=tuple(no_job)
    )


def _job_on(body: bytes, page: str, now: datetime, page_text: bool) -> RawJob | None:
    """The page's JobPosting data block, else (on a page-text board) the page read as text."""
    if found := parse_job_postings(body, page, now):
        return replace(found[0], source_job_id=page, url=page)
    return posting_from_text(body, page) if page_text else None


def _changed(
    stored: tuple[str, ...], changed_at: dict[str, datetime], since: datetime | None
) -> list[str]:
    """Stored pages the sitemap says changed after the last good read. Some sitemap generators
    stamp every page with their build time; when most pages claim a change, none is believed."""
    if since is None:
        return []
    changed = [page for page in stored if (when := changed_at.get(page)) and when > since]
    return [] if len(changed) * 2 > len(stored) else changed


async def _robots(fetch: Fetch, root: str) -> Robots:
    try:
        return parse_robots(await fetch("GET", f"{root}/robots.txt", None), root)
    except BoardReadError as exc:
        # No file means no rules. A refused or failing one is not "allowed": try again later.
        if exc.code in _GONE:
            return Robots.missing()
        raise


async def _job_pages(
    fetch: Fetch, listed: Fetch, root: str, robots: Robots
) -> tuple[list[str], dict[str, datetime], bool]:
    """Allowed job pages from the sitemaps, when each last changed (if the sitemap says), and
    whether every sitemap was read whole. Only a sitemap robots.txt names may be kept on another
    site (the sitemap standard allows it: the site's owner named it); what it lists must still be
    on this site."""
    waiting = list(robots.sitemaps or (f"{root}/sitemap.xml",))
    done: set[str] = set()
    pages: dict[str, None] = {}
    changed_at: dict[str, datetime] = {}
    whole = True
    while waiting and len(done) < MAX_SITEMAPS:
        sitemap = waiting.pop(0)
        if sitemap in done:
            continue
        done.add(sitemap)
        if not robots.allows(sitemap):
            continue
        try:
            asker = listed if sitemap in robots.sitemaps else fetch
            body = await asker("GET", sitemap, None)
        except BoardReadError as exc:
            if exc.code in _GONE:
                continue
            raise
        xml, unpacked_whole = unpack(body)
        found, children = parse_sitemap(xml, root)
        changed_at.update(parse_lastmods(xml, root))
        whole = whole and unpacked_whole and len(found) + len(children) < MAX_LOCATIONS
        waiting.extend(child for child in children if child not in done)
        for page in found:
            if _JOB_PATH.search(urlsplit(page).path) and robots.allows(page):
                pages[page] = None
    return list(pages), changed_at, whole and not [s for s in waiting if s not in done]


def _one_answer_is_not_enough(body: bytes, root: str) -> list[RawJob]:
    raise BadExtractionError("a careers site is read page by page")


READER = Reader(
    NAME,
    "",
    lambda root: root,
    _one_answer_is_not_enough,
    max_bytes=MAX_UNPACKED,  # a big sitemap (one real one is 5.7 MB) is read whole, not refused
    paged=read,
    same_host=True,
)
TEXT_READER = replace(READER, name=TEXT_NAME)

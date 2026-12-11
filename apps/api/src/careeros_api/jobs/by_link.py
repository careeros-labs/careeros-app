"""Make a job from one link the person pasted, on their click. One page is read, nothing more.

A posting on a known ATS board is found in that board's own list (the same reader the sources use);
any other page gives its JobPosting block (JSON-LD) or its visible text. Every request goes through
safe_fetch (public http(s) only, size and time limits), one request per host every HOST_GAP
seconds for all users together. The page is untrusted data, never instructions.
"""

import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

import anyio
import httpx2

from careeros_api.jobs import capture
from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.poster import poster_kind
from careeros_api.jobs.schemas import CapturedPostingIn
from careeros_api.jobs.text import html_to_text
from careeros_api.mail.pages import _WALL, MIN_TEXT, PAGE_BYTES
from careeros_api.mailjobs import posting_on, visible_text
from careeros_api.platform.errors import AppError, PageNotReadableError, UrlNotAllowedError
from careeros_api.platform.net import safe_fetch
from careeros_api.platform.net.fetch import Fetched, Resolver
from careeros_api.sources.readers import parse_board_url

logger = logging.getLogger(__name__)
Turn = Callable[[str], Awaitable[int | None]]
MAX_WAITS = 3
_JOB_WORDS = re.compile(
    r"responsibilit|qualification|requirement|experience|apply|salary|benefits", re.IGNORECASE
)
_TITLE = re.compile(r"<title[^>]*>(.{1,300}?)</title>", re.IGNORECASE | re.DOTALL)


async def read_link(
    client: httpx2.AsyncClient,
    resolver: Resolver,
    turn: Turn,
    key: str,
    link: str,
) -> capture.Captured:
    """The private job to store for this link, or PageNotReadableError."""
    now = datetime.now(UTC)
    try:
        found = await _on_board(client, resolver, turn, key, link) or await _on_page(
            client, resolver, turn, key, link, now
        )
    except UrlNotAllowedError:
        raise
    except AppError, httpx2.TransportError, ValueError:
        logger.info("jobs.by_link_failed")
        raise PageNotReadableError from None
    if found is None:
        raise PageNotReadableError
    return found


async def _get(
    client: httpx2.AsyncClient,
    resolver: Resolver,
    turn: Turn,
    url: str,
    max_bytes: int,
    same_host: bool = False,
    accept: str | None = None,
) -> Fetched:
    host = urlsplit(url).hostname or ""
    for _ in range(MAX_WAITS):
        wait = await turn(host)
        if wait is None:
            break
        await anyio.sleep(wait)
    else:
        raise PageNotReadableError
    return await safe_fetch(
        client, url, max_bytes=max_bytes, resolver=resolver, same_host=same_host, accept=accept
    )


async def _on_board(
    client: httpx2.AsyncClient, resolver: Resolver, turn: Turn, key: str, link: str
) -> capture.Captured | None:
    """The posting inside its ATS board's list, or None (not a board link, or not in the list)."""
    try:
        reader, slug = parse_board_url(link)
    except ValueError:
        return None
    if reader.paged is not None:  # a Workday-style board cannot be listed in one request
        return None
    answer = await _get(
        client,
        resolver,
        turn,
        reader.api_url(slug),
        reader.max_bytes,
        reader.same_host,
        reader.accept,
    )
    if answer.status != 200:
        return None
    path = {part for part in urlsplit(link).path.split("/") if part}
    for raw in reader.parse(answer.body, slug):
        if raw.source_job_id and (
            raw.source_job_id in path or capture.canonical_url(raw.url or link) == link
        ):
            job = type(raw)(**{**raw.__dict__, "source_job_id": key, "url": link})
            facts = to_facts(job, raw.company) | {
                "poster_kind": poster_kind(raw.company, job.text, own_board=False)
            }
            return capture.Captured(job=job, facts=facts, raw={"company": raw.company})
    return None


async def _on_page(
    client: httpx2.AsyncClient,
    resolver: Resolver,
    turn: Turn,
    key: str,
    link: str,
    now: datetime,
) -> capture.Captured | None:
    answer = await _get(client, resolver, turn, link, PAGE_BYTES)
    if answer.status != 200 or _WALL.search(urlsplit(answer.url).path):
        return None  # gone, blocked or a sign-in wall: we never try to get around it
    page = answer.body.decode("utf-8", "replace")
    posting = posting_on(page)
    if posting is not None and html_to_text(posting.description).strip():
        return capture.read(key, link, posting, None, now)
    text = visible_text(page)
    if len(text) < MIN_TEXT or len({m.lower() for m in _JOB_WORDS.findall(text)}) < 2:
        return None  # an article or an error page, not a job
    title = _TITLE.search(page)
    posting = (posting or CapturedPostingIn()).model_copy(
        update={"title": html_to_text(title.group(1)) if title else None}
    )
    return capture.read(key, link, posting, text, now)

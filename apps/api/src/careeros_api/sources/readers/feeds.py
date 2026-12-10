"""A company's own RSS or Atom job feed: one GET, one job per <item> or <entry>.

Read by plain text search, never an XML parser: no entities, nothing for a hostile feed to
expand. Every search looks forward from a known place and the items do not overlap, so a feed is
read in linear time even when its tags are never closed.
"""

import html
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from itertools import islice
from urllib.parse import urlsplit

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, html_to_text
from careeros_api.sources.readers.careers_site import site_root
from careeros_api.sources.readers.common import (
    MAX_LINK,
    BadExtractionError,
    BoardRead,
    Fetch,
    Reader,
    checked,
    iso_time,
    link_on,
)

NAME = "job_feed"
MAX_ITEMS = 1_000
MAX_ITEM_BYTES = 200_000  # one job; the rest of a longer item is not read
_ROOT = re.compile(rb"<(rss|feed|rdf:RDF)\b", re.I)
_ITEM = re.compile(rb"<(item|entry)\b", re.I)
_HREF = re.compile(rb"""\bhref\s*=\s*["']([^"'<>]{1,2000})["']""", re.I)
_REL = re.compile(rb"""\brel\s*=\s*["']([^"'<>]{0,40})["']""", re.I)
_LINK_TAG = re.compile(rb"<link\b([^<>]{0,3000})>", re.I)


def feed_address(url: str) -> str:
    """The stored form of a feed: https on a public site, no fragment."""
    parts = urlsplit(url.strip())
    query = f"?{parts.query}" if parts.query else ""
    return f"{site_root(url)}{parts.path or '/'}{query}"


def parse(body: bytes, feed: str) -> list[RawJob]:
    return _parse(body, feed)[0]


async def read(fetch: Fetch, feed: str, known: frozenset[str], now: datetime) -> BoardRead:
    """One GET. A feed cut at the cap is an incomplete read: the jobs past it were not seen."""
    jobs, whole = _parse(await fetch("GET", feed, None), feed)
    return BoardRead(jobs, complete=whole)


def _parse(body: bytes, feed: str) -> tuple[list[RawJob], bool]:
    """The jobs, and whether every item of the feed was read."""
    if not _ROOT.search(body[:5_000]):
        raise BadExtractionError("not an RSS or Atom feed")
    host = (urlsplit(feed).hostname or "").lower()
    starts = [found.start() for found in islice(_ITEM.finditer(body), MAX_ITEMS + 1)]
    jobs = []
    for n, start in enumerate(starts[:MAX_ITEMS]):
        end = starts[n + 1] if n + 1 < len(starts) else len(body)
        jobs.append(_job(body[start : min(end, start + MAX_ITEM_BYTES)], host))
    return checked(jobs), len(starts) <= MAX_ITEMS


def _job(item: bytes, host: str) -> RawJob:
    link = link_on(_text(item, b"link"), host) or _atom_link(item, host) or ""
    posted = _text(item, b"pubDate")
    return RawJob(
        source_job_id=(_text(item, b"guid") or _text(item, b"id") or link)[:MAX_LINK],
        title=_text(item, b"title"),
        url=link,
        text=html_to_text(
            _text(item, b"content:encoded")
            or _text(item, b"description")
            or _text(item, b"content")
            or _text(item, b"summary")
        )[:MAX_TEXT],
        posted_at=_rss_date(posted)
        if posted
        else iso_time(_text(item, b"published")) or iso_time(_text(item, b"updated")),
    )


def _text(item: bytes, tag: bytes) -> str:
    """The first <tag>…</tag> of one item, CDATA opened and entities read as HTML ones."""
    opened = re.search(rb"<" + tag + rb"(\s[^<>]{0,500})?>", item, re.I)
    if opened is None:
        return ""
    closed = re.compile(rb"</" + tag + rb"\s*>", re.I).search(item, opened.end())
    if closed is None:
        return ""
    return _open_cdata(item[opened.end() : closed.start()].decode("utf-8", errors="replace"))


def _open_cdata(raw: str) -> str:
    """Text inside CDATA is kept as it is; text outside has its entities read as HTML ones."""
    out, at = [], 0
    while (start := raw.find("<![CDATA[", at)) != -1:
        end = raw.find("]]>", start + 9)
        if end == -1:
            break
        out += [html.unescape(raw[at:start]), raw[start + 9 : end]]
        at = end + 3
    out.append(html.unescape(raw[at:]))
    return "".join(out).strip()


def _atom_link(item: bytes, host: str) -> str | None:
    """Atom's <link href> to the job page: rel "alternate" or no rel."""
    for tag in _LINK_TAG.finditer(item):
        rel = _REL.search(tag[1])
        href = _HREF.search(tag[1])
        if href and (rel is None or rel[1].lower() == b"alternate"):
            link = link_on(html.unescape(href[1].decode("utf-8", errors="replace")), host)
            if link:
                return link
    return None


def _rss_date(value: str) -> datetime | None:
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


READER = Reader(NAME, "", lambda feed: feed, parse, paged=read, same_host=True)

"""A company's own RSS or Atom job feed as a board. The feed is untrusted: junk gives a bad read,
never a crash, and reading it never takes more than linear time. Fictional site (Example Bank)."""

import contextlib
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.sources import service
from careeros_api.sources.readers import feeds, reader_for_board
from careeros_api.sources.readers.common import BadExtractionError
from tests.sources.test_read_board import resolver, task_for
from tests.support.timing import best_cpu_seconds

FEED = "https://careers.example-bank.com/jobs/feed.xml"
SITE = "https://careers.example-bank.com"


def rss(*items: str) -> bytes:
    channel = "".join(items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{channel}</channel></rss>'.encode()


def test_c2_an_rss_feed_gives_one_job_per_item() -> None:
    body = rss(
        f"""<item>
  <title>Data Engineer &amp; Analyst</title>
  <link>{SITE}/jobs/1042</link>
  <guid isPermaLink="false">REQ-1042</guid>
  <description><![CDATA[<p>Build pipelines in Python.</p>]]></description>
  <pubDate>Mon, 04 Jan 2027 09:30:00 GMT</pubDate>
</item>""",
        f"<item><title>Analyst</title><link>{SITE}/jobs/7</link>"
        "<description>&lt;p&gt;Escaped HTML&lt;/p&gt;</description></item>",
    )
    jobs = feeds.parse(body, FEED)
    first, second = jobs
    assert (first.source_job_id, first.title, first.url) == (
        "REQ-1042",
        "Data Engineer & Analyst",
        f"{SITE}/jobs/1042",
    )
    assert first.text == "Build pipelines in Python."
    assert first.posted_at == datetime(2027, 1, 4, 9, 30, tzinfo=UTC)
    # no guid: the link is the id
    assert (second.source_job_id, second.text) == (f"{SITE}/jobs/7", "Escaped HTML")


def test_c2_an_atom_feed_gives_one_job_per_entry() -> None:
    body = f"""<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title type="text">Platform Engineer</title>
    <link rel="self" href="{SITE}/api/jobs/9"/>
    <link rel="alternate" href="{SITE}/jobs/9"/>
    <id>tag:example-bank.com,2027:job-9</id>
    <updated>2027-01-05T10:00:00Z</updated>
    <summary type="html">&lt;p&gt;Run the platform.&lt;/p&gt;</summary>
  </entry>
</feed>""".encode()
    (job,) = feeds.parse(body, FEED)
    assert (job.source_job_id, job.title, job.url) == (
        "tag:example-bank.com,2027:job-9",
        "Platform Engineer",
        f"{SITE}/jobs/9",
    )
    assert job.text == "Run the platform."
    assert job.posted_at == datetime(2027, 1, 5, 10, tzinfo=UTC)


def test_c2_feed_links_off_the_site_are_not_trusted() -> None:
    body = rss(
        "<item><title>A</title><link>https://evil.example.net/jobs/1</link></item>",
        "<item><title>B</title><link>http://careers.example-bank.com/jobs/2</link></item>",
        f"<item><title>C</title><link>{SITE}/jobs/3</link></item>",
        f"<item><title>D</title><link>{SITE}/jobs/4</link></item>",
        f"<item><title>E</title><link>{SITE}/jobs/5</link></item>",
    )
    assert [job.url for job in feeds.parse(body, FEED)] == [
        f"{SITE}/jobs/3",
        f"{SITE}/jobs/4",
        f"{SITE}/jobs/5",
    ]


def test_c2_an_empty_feed_is_an_empty_board_but_junk_is_a_bad_read() -> None:
    assert feeds.parse(rss(), FEED) == []
    for junk in (b"<html><body>Careers</body></html>", b"\x1f\x8b gzip", b""):
        with pytest.raises(BadExtractionError):
            feeds.parse(junk, FEED)


def test_c2_no_entity_is_expanded() -> None:
    body = b'<!DOCTYPE rss [<!ENTITY big "aaaaaaaaaa">]>' + rss(
        f"<item><title>&big;&big;</title><link>{SITE}/jobs/1</link></item>"
    )
    (job,) = feeds.parse(body, FEED)
    assert job.title == "&big;&big;"


@pytest.mark.parametrize(
    "body",
    [
        b"<rss>" + b"<item><title>x" * 50_000,  # items and titles never closed
        b"<rss><item>" + b"<link>x" * 50_000 + b"</item>",
        b"<feed>" + b"<entry><link href='x'" * 50_000,
    ],
)
def test_c2_a_hostile_feed_is_read_in_linear_time(body: bytes) -> None:
    def read() -> None:
        with contextlib.suppress(BadExtractionError):
            feeds.parse(body, FEED)

    assert best_cpu_seconds(read, limit=0.5) < 0.5


def items(count: int) -> bytes:
    return rss(
        *(f"<item><title>Job {n}</title><link>{SITE}/jobs/{n}</link></item>" for n in range(count))
    )


def test_c2_items_past_the_cap_wait() -> None:
    assert len(feeds.parse(items(feeds.MAX_ITEMS + 10), FEED)) == feeds.MAX_ITEMS


@pytest.mark.anyio
@pytest.mark.parametrize(("count", "complete"), [(3, True), (feeds.MAX_ITEMS + 1, False)])
async def test_c2_a_feed_cut_at_the_cap_is_an_incomplete_read(count: int, complete: bool) -> None:
    """Jobs past the cap were not read, so they must not be taken as closed."""

    async def fetch(method: str, url: str, body: dict[str, Any] | None) -> bytes:
        assert (method, url) == ("GET", FEED)
        return items(count)

    paged = feeds.READER.paged
    assert paged is not None
    got = await paged(fetch, FEED, frozenset(), datetime(2027, 1, 10, tzinfo=UTC))
    assert (len(got.postings), got.complete) == (min(count, feeds.MAX_ITEMS), complete)


@pytest.mark.parametrize(
    ("url", "stored"),
    [
        (FEED, FEED),
        ("https://Careers.Example-Bank.com/jobs/feed.xml#top", FEED),
        ("https://careers.example-bank.com/feed?team=data", f"{SITE}/feed?team=data"),
    ],
)
def test_c2_a_feed_board_is_its_https_address(url: str, stored: str) -> None:
    assert feeds.feed_address(url) == stored


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.example-bank.com/feed",
        "https://careers.example-bank.com:8443/feed",
        "https://user@careers.example-bank.com/feed",
        "https://10.0.0.1/feed",
        "https://localhost/feed",
    ],
)
def test_c2_only_a_public_https_feed_can_be_a_board(url: str) -> None:
    with pytest.raises(ValueError, match="Not a public https"):
        feeds.feed_address(url)


def test_c2_the_stored_reader_name_picks_the_feed_reader() -> None:
    reader, slug = reader_for_board("job_feed", FEED)
    assert (reader.name, slug) == ("job_feed", FEED)
    assert reader.api_url(slug) == FEED


@pytest.mark.anyio
async def test_c2_a_feed_board_is_added_and_read_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    host = f"careers.example-bank-{uuid7().hex[-12:]}.com"
    feed = f"https://{host}/jobs/feed.xml"
    body = rss(f"<item><title>Data Engineer</title><link>https://{host}/jobs/1</link></item>")

    def answer(request: httpx2.Request) -> httpx2.Response:
        # safe_fetch connects to the checked address and names the site in the Host header.
        asked = f"https://{request.headers['host']}{request.url.raw_path.decode()}"
        if asked != feed:
            return httpx2.Response(404)
        return httpx2.Response(200, content=body, headers={"content-type": "application/rss+xml"})

    board_id = await service.add_board(ingest_pool, feed, "Example Bank", "normal", "job_feed")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        board = conn.execute(
            "SELECT reader, url, host, fail_count FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
        jobs = conn.execute(
            "SELECT source_job_id, title FROM jobs WHERE board_id = %s", (board_id,)
        ).fetchall()
    assert board == ("job_feed", feed, host, 0)
    assert jobs == [(f"https://{host}/jobs/1", "Data Engineer")]

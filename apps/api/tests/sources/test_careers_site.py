"""A company's own careers site as a board: robots.txt, then sitemaps, then a budget of new job
pages, each read for its schema.org JobPosting. Fictional site (Example Bank)."""

import gzip
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.sources import service
from careeros_api.sources.readers import CHOSEN_READERS, parse_board_url, reader_for_board
from careeros_api.sources.readers import careers_site as site
from careeros_api.sources.readers.common import (
    BadExtractionError,
    BoardReadError,
    ReadBudgetSpentError,
)
from careeros_api.sources.readers.sitemaps import MAX_UNPACKED
from tests.sources.test_page_text import page as plain_job_page
from tests.sources.test_read_board import resolver, task_for

pytestmark = pytest.mark.anyio

ROOT = "https://careers.example-bank.com"
NOW = datetime(2027, 1, 10, tzinfo=UTC)


def job_page(n: int) -> bytes:
    posting = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": f"Data Engineer {n}",
        "description": "<p>Build pipelines.</p>",
        "identifier": f"REQ-{n}",
        "datePosted": "2027-01-04",
    }
    return f'<script type="application/ld+json">{json.dumps(posting)}</script>'.encode()


def sitemap(*paths: str, index: bool = False) -> bytes:
    tag, outer = ("sitemap", "sitemapindex") if index else ("url", "urlset")
    rows = "".join(f"<{tag}><loc>{ROOT}{p}</loc></{tag}>" for p in paths)
    return f"<{outer}>{rows}</{outer}>".encode()


class FakeSite:
    """Answers by address: bytes = 200, an int = that status, a text = that error code, a missing
    address = 404."""

    def __init__(self, pages: dict[str, bytes | int | str], budget: int = 1_000) -> None:
        self.pages = pages
        self.asked: list[str] = []
        self.budget = budget

    async def __call__(self, method: str, url: str, body: dict[str, Any] | None) -> bytes:
        if len(self.asked) >= self.budget:
            raise ReadBudgetSpentError
        self.asked.append(url)
        answer = self.pages.get(url, 404)
        if isinstance(answer, int):
            raise BoardReadError(f"http_{answer}")
        if isinstance(answer, str):
            raise BoardReadError(answer)
        return answer


ROBOTS = f"Sitemap: {ROOT}/sitemap.xml".encode()


def simple_site(*jobs: int, robots: bytes | int | str = ROBOTS) -> FakeSite:
    pages: dict[str, bytes | int | str] = {
        f"{ROOT}/robots.txt": robots,
        f"{ROOT}/sitemap.xml": sitemap("/about", *(f"/jobs/{n}" for n in jobs)),
        f"{ROOT}/about": b"<html>About us</html>",
    }
    pages.update({f"{ROOT}/jobs/{n}": job_page(n) for n in jobs})
    return FakeSite(pages)


async def test_c2_a_careers_site_is_read_from_its_sitemap() -> None:
    fake = simple_site(1, 2)
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [(j.source_job_id, j.title) for j in got.postings] == [
        (f"{ROOT}/jobs/1", "Data Engineer 1"),
        (f"{ROOT}/jobs/2", "Data Engineer 2"),
    ]
    assert got.complete
    assert f"{ROOT}/about" not in fake.asked  # not a job page


async def test_c2_known_pages_are_seen_not_fetched_again() -> None:
    fake = simple_site(1, 2)
    got = await site.read(fake, ROOT, frozenset({f"{ROOT}/jobs/1"}), NOW)
    assert got.seen_ids == (f"{ROOT}/jobs/1",)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/2"]
    assert f"{ROOT}/jobs/1" not in fake.asked


async def test_c2_robots_rules_are_kept() -> None:
    robots = b"User-agent: *\nDisallow: /jobs/2\nSitemap: " + ROOT.encode() + b"/sitemap.xml"
    fake = simple_site(1, 2, robots=robots)
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1"]
    assert f"{ROOT}/jobs/2" not in fake.asked


async def test_c2_everything_blocked_reads_no_page() -> None:
    fake = simple_site(1, robots=b"User-agent: *\nDisallow: /\n")
    with pytest.raises(BadExtractionError):
        await site.read(fake, ROOT, frozenset(), NOW)
    assert fake.asked == [f"{ROOT}/robots.txt"]


async def test_c2_no_robots_file_uses_the_usual_sitemap_address() -> None:
    got = await site.read(simple_site(1, robots=404), ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1"]


@pytest.mark.parametrize("status", [403, 503])
async def test_c2_a_refused_or_failing_robots_file_stops_the_read(status: int) -> None:
    fake = simple_site(1, robots=status)
    with pytest.raises(BoardReadError):
        await site.read(fake, ROOT, frozenset(), NOW)
    assert fake.asked == [f"{ROOT}/robots.txt"]


async def test_c2_a_crawl_delay_site_is_read_and_its_wait_is_left_to_the_shared_spacing() -> None:
    # The worker's HostSpacing learns the delay from this robots.txt (test_host_spacing.py), so
    # the reader itself never waits as well: one gap per host, never two.
    robots = b"User-agent: *\nCrawl-delay: 5\nSitemap: " + ROOT.encode() + b"/sitemap.xml"
    fake = simple_site(1, 2, robots=robots)
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert len(got.postings) == 2
    assert not hasattr(site, "_wait")


async def test_c2_a_crawl_delay_longer_than_a_read_can_wait_skips_the_site() -> None:
    robots = b"User-agent: *\nCrawl-delay: 120\n"
    fake = simple_site(1, robots=robots)
    with pytest.raises(BoardReadError, match="crawl_delay"):
        await site.read(fake, ROOT, frozenset(), NOW)
    assert fake.asked == [f"{ROOT}/robots.txt"]


async def test_c2_a_job_page_that_moves_to_another_site_is_skipped() -> None:
    fake = simple_site(1, 2)
    fake.pages[f"{ROOT}/jobs/1"] = "redirect_off_site"
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/2"]
    off_site_robots = simple_site(1, robots="redirect_off_site")
    with pytest.raises(BoardReadError, match="redirect_off_site"):
        await site.read(off_site_robots, ROOT, frozenset(), NOW)


async def test_c2_a_sitemap_index_is_followed() -> None:
    fake = FakeSite(
        {
            f"{ROOT}/robots.txt": 404,
            f"{ROOT}/sitemap.xml": sitemap("/sitemap-jobs.xml", index=True),
            f"{ROOT}/sitemap-jobs.xml": sitemap("/jobs/7"),
            f"{ROOT}/jobs/7": job_page(7),
        }
    )
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/7"]


async def test_c2_a_gzipped_sitemap_is_read_like_a_plain_one() -> None:
    fake = FakeSite(
        {
            f"{ROOT}/robots.txt": f"Sitemap: {ROOT}/sitemap-jobs.xml.gz".encode(),
            f"{ROOT}/sitemap-jobs.xml.gz": gzip.compress(sitemap("/jobs/8")),
            f"{ROOT}/jobs/8": job_page(8),
        }
    )
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/8"]
    assert got.complete


async def test_c2_a_sitemap_that_unpacks_too_big_makes_an_incomplete_read() -> None:
    rows = sitemap("/jobs/9")
    huge = rows.replace(b"</urlset>", b" " * (MAX_UNPACKED + 10) + b"</urlset>")
    fake = FakeSite(
        {
            f"{ROOT}/robots.txt": f"Sitemap: {ROOT}/sitemap.xml.gz".encode(),
            f"{ROOT}/sitemap.xml.gz": gzip.compress(huge),
            f"{ROOT}/jobs/9": job_page(9),
        }
    )
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/9"]
    assert not got.complete  # nothing expires on a cut list


SINCE = datetime(2027, 1, 8, tzinfo=UTC)  # the board's last good read


def dated_site(stamps: dict[int, str]) -> FakeSite:
    rows = "".join(
        f"<url><loc>{ROOT}/jobs/{n}</loc><lastmod>{day}</lastmod></url>"
        for n, day in stamps.items()
    )
    pages: dict[str, bytes | int | str] = {
        f"{ROOT}/robots.txt": ROBOTS,
        f"{ROOT}/sitemap.xml": f"<urlset>{rows}</urlset>".encode(),
    }
    pages.update({f"{ROOT}/jobs/{n}": job_page(n) for n in stamps})
    return FakeSite(pages)


def known(*jobs: int) -> frozenset[str]:
    return frozenset(f"{ROOT}/jobs/{n}" for n in jobs)


async def test_c2_a_stored_page_changed_since_the_last_read_is_read_again() -> None:
    fake = dated_site({1: "2027-01-09", 2: "2027-01-02", 3: "2027-01-03", 4: "2027-01-10"})
    got = await site.read(fake, ROOT, known(1, 2, 3), NOW, since=SINCE)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/4", f"{ROOT}/jobs/1"]
    assert f"{ROOT}/jobs/2" not in fake.asked
    assert set(got.seen_ids) == known(1, 2, 3)


async def test_c2_without_a_last_read_nothing_stored_is_read_again() -> None:
    fake = dated_site({1: "2027-01-09", 2: "2027-01-02", 3: "2027-01-03"})
    got = await site.read(fake, ROOT, known(1, 2, 3), NOW)
    assert got.postings == []


async def test_c2_a_sitemap_that_says_most_pages_changed_is_not_trusted() -> None:
    fake = dated_site({1: "2027-01-09", 2: "2027-01-09", 3: "2027-01-02"})
    got = await site.read(fake, ROOT, known(1, 2, 3), NOW, since=SINCE)
    assert got.postings == []  # a generator that stamps every page with its build time


async def test_c2_only_a_few_changed_pages_are_read_again_per_read() -> None:
    stamps = {
        n: ("2027-01-09" if n <= site.MAX_REREADS + 2 else "2027-01-02") for n in range(1, 30)
    }
    fake = dated_site(stamps)
    got = await site.read(fake, ROOT, known(*stamps), NOW, since=SINCE)
    assert len(got.postings) == site.MAX_REREADS


async def test_c2_no_sitemap_or_no_job_pages_is_a_bad_read_not_an_empty_board() -> None:
    with pytest.raises(BadExtractionError):
        await site.read(FakeSite({f"{ROOT}/robots.txt": 404}), ROOT, frozenset(), NOW)
    only_about = FakeSite({f"{ROOT}/robots.txt": 404, f"{ROOT}/sitemap.xml": sitemap("/about")})
    with pytest.raises(BadExtractionError):
        await site.read(only_about, ROOT, frozenset(), NOW)


async def test_c2_a_closed_job_page_is_skipped() -> None:
    fake = simple_site(1, 2)
    fake.pages[f"{ROOT}/jobs/2"] = 404
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1"]
    assert got.complete


async def test_c2_new_pages_wait_when_the_page_budget_is_used() -> None:
    fake = simple_site(*range(site.MAX_NEW_PAGES + 5))
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert len(got.postings) == site.MAX_NEW_PAGES
    assert not got.complete  # nothing may expire on a cut read


async def test_c2_pages_left_for_the_next_read_say_so_so_it_comes_soon() -> None:
    got = await site.read(simple_site(*range(site.MAX_NEW_PAGES + 5)), ROOT, frozenset(), NOW)
    assert got.waiting
    got = await site.read(simple_site(*range(site.MAX_NEW_PAGES)), ROOT, frozenset(), NOW)
    assert not got.waiting  # all of them fit in this read


async def test_c2_pages_without_a_job_are_named_and_skipped_on_the_next_read() -> None:
    # Pages without a posting are never stored as jobs, so unless they are remembered they stay
    # "new" and take the first places of every read, and the jobs behind them are never read.
    fake = simple_site(*range(site.MAX_NEW_PAGES + 5))
    empty = [f"{ROOT}/jobs/{n}" for n in range(site.MAX_NEW_PAGES)]
    for page in empty:
        fake.pages[page] = b"<html><p>Our teams</p></html>"
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert (got.postings, sorted(got.no_job)) == ([], sorted(empty))
    assert got.waiting  # this read learned something, so the next one comes soon
    fake.asked.clear()
    got = await site.read(fake, ROOT, frozenset(), NOW, skip=frozenset(empty))
    assert len(got.postings) == 5
    assert not set(empty) & set(fake.asked)
    assert (got.no_job, got.waiting, got.complete) == ((), False, True)


async def test_c2_a_job_page_that_is_gone_is_named_too() -> None:
    fake = simple_site(1, 2)
    fake.pages[f"{ROOT}/jobs/2"] = 404
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert got.no_job == (f"{ROOT}/jobs/2",)


async def test_c2_a_spent_request_budget_ends_the_read_with_what_it_has() -> None:
    fake = simple_site(1, 2, 3)
    fake.budget = 3  # robots, sitemap, one page
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1"]
    assert not got.complete
    assert got.waiting  # pages 2 and 3 are still to read


@pytest.mark.parametrize(
    ("url", "root"),
    [
        ("https://careers.example-bank.com/jobs?x=1", ROOT),
        ("https://Careers.Example-Bank.com", ROOT),
    ],
)
def test_c2_a_careers_site_board_is_its_https_root(url: str, root: str) -> None:
    assert site.site_root(url) == root


@pytest.mark.parametrize(
    "url",
    [
        "http://careers.example-bank.com",
        "https://careers.example-bank.com:8443",
        "https://user@careers.example-bank.com",
        "https://localhost",
        "https://10.0.0.1",
        "ftp://careers.example-bank.com",
    ],
)
def test_c2_only_a_public_https_site_can_be_a_careers_site(url: str) -> None:
    with pytest.raises(ValueError, match="Not a public https careers site"):
        site.site_root(url)


def test_c2_the_stored_reader_name_picks_the_careers_site_reader() -> None:
    reader, slug = reader_for_board("careers_site", ROOT)
    assert (reader.name, slug) == ("careers_site", ROOT)
    lever, lever_slug = reader_for_board("lever", "https://jobs.lever.co/example")
    assert (lever.name, lever_slug) == ("lever", "example")
    with pytest.raises(ValueError, match="board link"):
        parse_board_url(ROOT)  # never guessed from an ordinary link


async def test_c2_a_careers_site_board_is_added_and_read_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    host = f"careers.example-bank-{uuid7().hex[-12:]}.com"
    root = f"https://{host}"
    pages = {
        f"{root}/robots.txt": b"User-agent: *\nAllow: /\n",
        f"{root}/sitemap.xml": (
            f"<urlset><url><loc>{root}/jobs/1</loc></url>"
            f"<url><loc>{root}/jobs/2</loc></url></urlset>"
        ).encode(),
        f"{root}/jobs/1": job_page(1),
    }

    kinds = {".txt": "text/plain", ".xml": "application/xml; charset=utf-8"}
    asked: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        # safe_fetch connects to the checked address and names the site in the Host header.
        path = request.url.raw_path.decode()
        asked.append(request.headers["host"])
        if path == "/jobs/2":  # this job moved to an ATS on another site
            return httpx2.Response(302, headers={"location": "https://boards.example.net/x/2"})
        body = pages.get(f"https://{request.headers['host']}{path}")
        if body is None:
            return httpx2.Response(404)
        kind = kinds.get(path[path.rfind(".") :], "text/html")
        return httpx2.Response(200, content=body, headers={"content-type": kind})

    board_id = await service.add_board(
        ingest_pool, f"{root}/careers", "Example Bank", "normal", "careers_site"
    )
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        board = conn.execute(
            "SELECT reader, url, host, fail_count FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
        jobs = conn.execute(
            "SELECT source_job_id, title FROM jobs WHERE board_id = %s", (board_id,)
        ).fetchall()
    assert board == ("careers_site", root, host, 0)
    assert jobs == [(f"{root}/jobs/1", "Data Engineer 1")]
    assert set(asked) == {host}  # the other site was never asked


async def test_c2_a_board_with_pages_left_is_read_again_in_15_minutes_until_caught_up(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    root = f"https://careers.example-bank-{uuid7().hex[-12:]}.com"
    jobs = range(site.MAX_NEW_PAGES + 3)
    rows = "".join(f"<url><loc>{root}/jobs/{n}</loc></url>" for n in jobs)

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            return httpx2.Response(
                200,
                content=f"<urlset>{rows}</urlset>".encode(),
                headers={"content-type": "application/xml"},
            )
        n = int(path.rsplit("/", 1)[1])
        return httpx2.Response(200, content=job_page(n), headers={"content-type": "text/html"})

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", "careers_site")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read = service.make_read_board(ingest_pool, client, resolver, pause=0)

    def wait_and_count() -> tuple[timedelta, int]:
        with psycopg.connect(admin_db) as conn:
            row = conn.execute(
                "SELECT next_read_at - last_ok_at,"
                " (SELECT count(*) FROM jobs WHERE board_id = boards.id) FROM boards WHERE id = %s",
                (board_id,),
            ).fetchone()
        assert row is not None
        return row[0], row[1]

    await read(task_for(board_id))
    assert wait_and_count() == (service.CATCH_UP, site.MAX_NEW_PAGES)
    await read(task_for(board_id))
    assert wait_and_count() == (service.READ_EVERY["normal"], len(jobs))  # caught up


async def test_c2_empty_pages_before_the_jobs_no_longer_hide_them_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    # A sitemap that lists 20 category pages before 30 job pages: every job is read in 3 reads.
    root = f"https://careers.example-bank-{uuid7().hex[-12:]}.com"
    empty = [f"/jobs/team-{n}" for n in range(site.MAX_NEW_PAGES)]
    paths = empty + [f"/jobs/{n}" for n in range(30)]
    rows = "".join(f"<url><loc>{root}{path}</loc></url>" for path in paths)
    asked: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        asked.append(path)
        if path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            body = f"<urlset>{rows}</urlset>".encode()
            return httpx2.Response(200, content=body, headers={"content-type": "application/xml"})
        if path in empty:
            return httpx2.Response(200, text="<html>Our teams</html>")
        n = int(path.rsplit("/", 1)[1])
        return httpx2.Response(200, content=job_page(n), headers={"content-type": "text/html"})

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", "careers_site")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read = service.make_read_board(ingest_pool, client, resolver, pause=0)
    for _ in range(3):
        await read(task_for(board_id))

    def stored() -> int:
        with psycopg.connect(admin_db) as conn:
            row = conn.execute(
                "SELECT count(*) FROM jobs WHERE board_id = %s", (board_id,)
            ).fetchone()
        assert row is not None
        return int(row[0])

    assert stored() == 30
    assert sum(path in empty for path in asked) == len(empty)  # each empty page asked once

    # Long after, an empty page is asked again, in case it holds a job by then.
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE board_pages_without_job SET checked_at = checked_at - %s WHERE board_id = %s",
            (service.RECHECK_EMPTY_PAGES, board_id),
        )
    asked.clear()
    await read(task_for(board_id))
    assert sorted(path for path in asked if path in empty) == sorted(empty)


async def test_c2_a_changed_page_is_read_again_and_its_job_updated_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    host = f"careers.example-bank-{uuid7().hex[-12:]}.com"
    root = f"https://{host}"
    stamps = {1: "2026-06-01", 2: "2025-06-01", 3: "2025-06-01"}

    def sitemap_now() -> bytes:
        rows = "".join(
            f"<url><loc>{root}/jobs/{n}</loc><lastmod>{day}</lastmod></url>"
            for n, day in stamps.items()
        )
        return f"<urlset>{rows}</urlset>".encode()

    titles = {1: "Data Engineer", 2: "Analyst", 3: "Tester"}

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            return httpx2.Response(
                200, content=sitemap_now(), headers={"content-type": "application/xml"}
            )
        n = int(path.rsplit("/", 1)[1])
        page = job_page(n).replace(f"Data Engineer {n}".encode(), titles[n].encode())
        return httpx2.Response(200, content=page, headers={"content-type": "text/html"})

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", "careers_site")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    read = service.make_read_board(ingest_pool, client, resolver, pause=0)
    await read(task_for(board_id))
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE boards SET last_ok_at = '2026-01-01T00:00:00Z' WHERE id = %s", (board_id,)
        )
    titles[1] = "Senior Data Engineer"
    await read(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        jobs = conn.execute(
            "SELECT source_job_id, title FROM jobs WHERE board_id = %s ORDER BY source_job_id",
            (board_id,),
        ).fetchall()
    assert jobs == [
        (f"{root}/jobs/1", "Senior Data Engineer"),
        (f"{root}/jobs/2", "Analyst"),
        (f"{root}/jobs/3", "Tester"),
    ]


async def test_c2_job_pages_listed_after_5000_other_rows_are_found() -> None:
    # A real sitemap (10 Dec) lists 5,056 search and category pages before its first job page.
    others = [f"/employment/city-{n}-jobs/117/{n}" for n in range(5_100)]
    fake = simple_site()
    fake.pages[f"{ROOT}/sitemap.xml"] = sitemap(*others, "/jobs/1", "/jobs/2")
    fake.pages.update({f"{ROOT}/jobs/{n}": job_page(n) for n in (1, 2)})
    got = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1", f"{ROOT}/jobs/2"]
    assert got.complete


async def test_c2_a_page_text_board_reads_a_plain_job_page_a_plain_board_skips_it() -> None:
    fake = simple_site(1, 2)
    fake.pages[f"{ROOT}/jobs/2"] = plain_job_page()  # no JobPosting data block
    as_text = await site.read(fake, ROOT, frozenset(), NOW, page_text=True)
    assert [j.title for j in as_text.postings] == ["Data Engineer 1", "Data Engineer"]
    assert as_text.postings[1].raw == {"read_from": "page_text"}
    assert as_text.no_job == ()
    plain = await site.read(fake, ROOT, frozenset(), NOW)
    assert [j.title for j in plain.postings] == ["Data Engineer 1"]
    assert plain.no_job == (f"{ROOT}/jobs/2",)


def test_c2_a_page_text_board_is_chosen_never_guessed() -> None:
    assert site.TEXT_NAME in CHOSEN_READERS
    reader, slug = reader_for_board(site.TEXT_NAME, f"{ROOT}/careers")
    assert (reader.name, slug) == (site.TEXT_NAME, ROOT)
    with pytest.raises(ValueError, match="board link"):
        parse_board_url(f"{ROOT}/jobs/1")  # a careers-site link alone names no reader


async def test_c2_a_page_text_board_is_added_and_read_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    root = f"https://careers.example-bank-{uuid7().hex[-12:]}.com"
    plain = plain_job_page()

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            body = f"<urlset><url><loc>{root}/jobs/r-1042</loc></url></urlset>".encode()
            return httpx2.Response(200, content=body, headers={"content-type": "application/xml"})
        return httpx2.Response(200, content=plain, headers={"content-type": "text/html"})

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", site.TEXT_NAME)
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        reader = conn.execute("SELECT reader FROM boards WHERE id = %s", (board_id,)).fetchone()
        jobs = conn.execute(
            "SELECT source_job_id, title FROM jobs WHERE board_id = %s", (board_id,)
        ).fetchall()
    assert reader == (site.TEXT_NAME,)
    assert jobs == [(f"{root}/jobs/r-1042", "Data Engineer")]


async def test_c2_a_sitemap_over_5_mb_is_read_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    # A real careers sitemap (10 Dec) is 5.7 MB: 24,753 rows. Bigger than a page, still bounded.
    root = f"https://careers.example-bank-{uuid7().hex[-12:]}.com"
    pad = "".join(
        f"<url><loc>{root}/category/healthcare-jobs/34088/{n}</loc>"
        "<lastmod>2026-12-10T23:40:26.0908608Z</lastmod></url>"
        for n in range(40_000)
    )
    rows = f"<urlset>{pad}<url><loc>{root}/jobs/1</loc></url></urlset>".encode()
    assert len(rows) > 5_000_000

    def answer(request: httpx2.Request) -> httpx2.Response:
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            return httpx2.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            return httpx2.Response(200, content=rows, headers={"content-type": "text/xml"})
        return httpx2.Response(200, content=job_page(1), headers={"content-type": "text/html"})

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", "careers_site")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        board = conn.execute("SELECT last_error FROM boards WHERE id = %s", (board_id,)).fetchone()
        jobs = conn.execute("SELECT title FROM jobs WHERE board_id = %s", (board_id,)).fetchall()
    assert board == (None,)
    assert jobs == [("Data Engineer 1",)]


async def test_c2_a_sitemap_robots_txt_names_may_be_kept_on_another_site() -> None:
    # The sitemap standard lets robots.txt name a sitemap kept elsewhere, such as at a job-ad site.
    fake = FakeSite(
        {
            f"{ROOT}/robots.txt": f"Sitemap: {ROOT}/jobsitemap".encode(),
            f"{ROOT}/jobsitemap": "redirect_off_site",
            f"{ROOT}/sitemap-jobs.xml": sitemap("/jobs/1"),
            f"{ROOT}/jobs/1": job_page(1),
        }
    )
    listed = FakeSite({f"{ROOT}/jobsitemap": sitemap("/sitemap-jobs.xml", index=True)})
    got = await site.read(fake, ROOT, frozenset(), NOW, listed=listed)
    assert [j.source_job_id for j in got.postings] == [f"{ROOT}/jobs/1"]
    assert listed.asked == [f"{ROOT}/jobsitemap"]  # its children and the pages stay on the site
    assert f"{ROOT}/jobsitemap" not in fake.asked


async def test_c2_only_a_sitemap_robots_txt_names_may_leave_the_site() -> None:
    fake = FakeSite({f"{ROOT}/robots.txt": 404, f"{ROOT}/sitemap.xml": "redirect_off_site"})
    listed = FakeSite({f"{ROOT}/sitemap.xml": sitemap("/jobs/1")})
    with pytest.raises(BoardReadError, match="redirect_off_site"):
        await site.read(fake, ROOT, frozenset(), NOW, listed=listed)
    assert listed.asked == []


async def test_c2_a_listed_sitemap_moved_to_a_vendor_is_read_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    host = f"careers.example-bank-{uuid7().hex[-12:]}.com"
    root = f"https://{host}"
    vendor = "feeds.example-vendor.net"
    rows = (
        f"<urlset><url><loc>{root}/jobs/1</loc></url><url><loc>{root}/jobs/2</loc></url>"
        f"<url><loc>https://{vendor}/jobs/9</loc></url></urlset>"
    ).encode()
    asked: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        at = request.headers["host"] + request.url.raw_path.decode()
        asked.append(at)
        if at == f"{host}/robots.txt":
            return httpx2.Response(200, text=f"User-agent: *\nSitemap: {root}/jobsitemap\n")
        if at == f"{host}/jobsitemap":
            return httpx2.Response(301, headers={"location": f"https://{vendor}/1814_Sitemap.xml"})
        if at == f"{vendor}/1814_Sitemap.xml":
            return httpx2.Response(200, content=rows, headers={"content-type": "text/xml"})
        if at == f"{host}/jobs/1":
            return httpx2.Response(200, content=job_page(1), headers={"content-type": "text/html"})
        if at == f"{host}/jobs/2":  # a job page that moves off the site is still not followed
            return httpx2.Response(302, headers={"location": f"https://{vendor}/jobs/2"})
        return httpx2.Response(404)

    board_id = await service.add_board(ingest_pool, root, "Example Bank", "normal", "careers_site")
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    await service.make_read_board(ingest_pool, client, resolver, pause=0)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        board = conn.execute("SELECT last_error FROM boards WHERE id = %s", (board_id,)).fetchone()
        jobs = conn.execute(
            "SELECT source_job_id FROM jobs WHERE board_id = %s", (board_id,)
        ).fetchall()
    assert board == (None,)
    assert jobs == [(f"{root}/jobs/1",)]
    assert [at for at in asked if at.startswith(vendor)] == [f"{vendor}/1814_Sitemap.xml"]

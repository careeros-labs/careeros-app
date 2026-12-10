"""robots.txt and sitemaps of a careers site, read before any job page is fetched. Pure parsing:
the files are untrusted, so junk gives "nothing found", never a crash."""

import gzip
import time
from datetime import UTC, datetime

from careeros_api.sources.readers.sitemaps import (
    MAX_LOCATIONS,
    MAX_UNPACKED,
    Robots,
    parse_lastmods,
    parse_robots,
    parse_sitemap,
    unpack,
)
from tests.support.timing import best_cpu_seconds

SITE = "https://careers.example-bank.com"


def test_c2_robots_rules_for_us_and_for_everyone() -> None:
    robots = parse_robots(
        b"User-agent: *\nDisallow: /search\n\n"
        b"User-agent: CareerOS\nDisallow: /internal\n\n"
        b"Sitemap: https://careers.example-bank.com/sitemap-jobs.xml\n",
        SITE,
    )
    assert robots.allows(f"{SITE}/jobs/1042")
    assert not robots.allows(f"{SITE}/internal/jobs")
    # our own group replaces the * group, as the robots standard says
    assert robots.allows(f"{SITE}/search")
    assert robots.sitemaps == (f"{SITE}/sitemap-jobs.xml",)


def test_c2_everything_blocked_means_no_request() -> None:
    robots = parse_robots(b"User-agent: *\nDisallow: /\n", SITE)
    assert not robots.allows(f"{SITE}/jobs/1042")


def test_c2_no_robots_file_allows_all_and_lists_no_sitemaps() -> None:
    assert Robots.missing().allows(f"{SITE}/jobs/1042")
    assert Robots.missing().sitemaps == ()


def test_c2_robots_sitemaps_must_be_on_the_same_site() -> None:
    robots = parse_robots(
        b"Sitemap: https://evil.example.net/s.xml\nSitemap: http://careers.example-bank.com/s.xml\n"
        b"Sitemap: https://careers.example-bank.com/ok.xml\n",
        SITE,
    )
    assert robots.sitemaps == (f"{SITE}/ok.xml",)


def test_c2_broken_robots_file_is_read_as_far_as_it_goes() -> None:
    robots = parse_robots(b"\xff\xfe\x00garbage\nUser-agent: *\nDisallow: /x\n", SITE)
    assert not robots.allows(f"{SITE}/x/1")
    assert robots.allows(f"{SITE}/jobs/1")


def test_c2_a_sitemap_lists_pages_and_child_sitemaps() -> None:
    body = b"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://careers.example-bank.com/jobs/1042</loc><lastmod>2027-01-04</lastmod></url>
  <url><loc> https://careers.example-bank.com/jobs/2001?src=a&amp;b=c </loc></url>
</urlset>"""
    pages, children = parse_sitemap(body, SITE)
    assert pages == (f"{SITE}/jobs/1042", f"{SITE}/jobs/2001?src=a&b=c")
    assert children == ()

    index = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://careers.example-bank.com/sitemap-jobs-1.xml</loc></sitemap>
</sitemapindex>"""
    assert parse_sitemap(index, SITE) == ((), (f"{SITE}/sitemap-jobs-1.xml",))


def test_c2_sitemap_addresses_off_the_site_or_not_https_are_dropped() -> None:
    body = b"""<urlset>
  <url><loc>https://evil.example.net/jobs/1</loc></url>
  <url><loc>http://careers.example-bank.com/jobs/2</loc></url>
  <url><loc>javascript:alert(1)</loc></url>
  <url><loc>https://careers.example-bank.com/jobs/3</loc></url>
</urlset>"""
    assert parse_sitemap(body, SITE) == ((f"{SITE}/jobs/3",), ())


def test_c2_a_huge_or_junk_sitemap_is_capped_or_empty() -> None:
    many = "".join(f"<url><loc>{SITE}/jobs/{n}</loc></url>" for n in range(MAX_LOCATIONS + 100))
    pages, _ = parse_sitemap(f"<urlset>{many}</urlset>".encode(), SITE)
    assert len(pages) == MAX_LOCATIONS
    assert parse_sitemap(b"\x1f\x8b gzip bytes", SITE) == ((), ())
    assert parse_sitemap(b"<!DOCTYPE x [<!ENTITY a 'b'>]><urlset>&a;</urlset>", SITE) == ((), ())


def test_c2_a_hostile_sitemap_is_read_in_linear_time() -> None:
    # Tags with no <loc> once made each match scan to the end of the file: hours for 5 MB.
    body = b"<urlset>" + b"<url>x</url>" * 50_000 + b"</urlset>"
    assert best_cpu_seconds(lambda: parse_sitemap(body, SITE), limit=0.5) < 0.5
    assert parse_sitemap(body, SITE) == ((), ())


def test_c2_the_root_element_decides_pages_or_child_sitemaps() -> None:
    mixed = (
        b"<sitemapindex><sitemap></sitemap></sitemapindex>"
        b"<urlset><url><loc>https://careers.example-bank.com/jobs/1</loc></url></urlset>"
    )
    assert parse_sitemap(mixed, SITE) == ((), ())  # both kinds: junk, never a page as a sitemap
    no_root = b"<loc>https://careers.example-bank.com/jobs/1</loc>"
    assert parse_sitemap(no_root, SITE) == ((), ())


def test_c2_a_gzipped_sitemap_is_unpacked_and_a_plain_one_left_as_it_is() -> None:
    plain = f"<urlset><url><loc>{SITE}/jobs/1</loc></url></urlset>".encode()
    assert unpack(gzip.compress(plain)) == (plain, True)
    assert unpack(plain) == (plain, True)


def test_c2_a_gzip_bomb_is_cut_at_the_limit_quickly() -> None:
    bomb = gzip.compress(b"<urlset>" + b" " * (MAX_UNPACKED * 4))
    started = time.perf_counter()
    body, whole = unpack(bomb)
    assert time.perf_counter() - started < 1.0
    assert (len(body), whole) == (MAX_UNPACKED, False)


def test_c2_a_broken_gzip_file_is_junk_not_a_crash() -> None:
    # Not whole: a sitemap we could not read must never count as "read whole, no jobs",
    # or two such reads in a row would expire every open job of the board.
    assert unpack(b"\x1f\x8b" + b"not really gzip") == (b"", False)
    assert parse_sitemap(unpack(b"\x1f\x8b\x08\x00broken")[0], SITE) == ((), ())


def test_c2_lastmod_is_read_per_page_in_the_usual_forms() -> None:
    body = (
        f"<urlset><url><loc>{SITE}/jobs/1</loc><lastmod>2027-01-05</lastmod></url>"
        f"<url><loc>{SITE}/jobs/2</loc><lastmod>2027-01-06T10:30:00Z</lastmod></url>"
        f"<url><loc>{SITE}/jobs/3</loc><lastmod>2027-01-07T10:30:00+05:30</lastmod></url>"
        f"<url><loc>{SITE}/jobs/4</loc></url>"
        f"<url><loc>{SITE}/jobs/5</loc><lastmod>last tuesday</lastmod></url>"
        f"<url><lastmod>2027-01-08</lastmod></url>"
        f"<url><loc>https://elsewhere.example.com/jobs/6</loc><lastmod>2027-01-08</lastmod></url>"
        "</urlset>"
    ).encode()
    assert parse_lastmods(body, SITE) == {
        f"{SITE}/jobs/1": datetime(2027, 1, 5, tzinfo=UTC),
        f"{SITE}/jobs/2": datetime(2027, 1, 6, 10, 30, tzinfo=UTC),
        f"{SITE}/jobs/3": datetime(2027, 1, 7, 5, 0, tzinfo=UTC),
    }


def test_c2_lastmod_of_a_sitemap_index_or_junk_is_nothing() -> None:
    index = f"<sitemapindex><sitemap><loc>{SITE}/s.xml</loc><lastmod>2027-01-05</lastmod>"
    assert parse_lastmods((index + "</sitemap></sitemapindex>").encode(), SITE) == {}
    assert parse_lastmods(b"\x00junk", SITE) == {}


def test_c2_lastmod_is_read_in_linear_time() -> None:
    body = b"<urlset>" + b"<lastmod>2027-01-05</lastmod><url>" * 50_000 + b"</urlset>"
    assert best_cpu_seconds(lambda: parse_lastmods(body, SITE), limit=0.5) < 0.5
    assert parse_lastmods(body, SITE) == {}

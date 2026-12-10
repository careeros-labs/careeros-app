"""robots.txt and sitemaps of a careers site: what CareerOS may read there, and where its job pages
are. Parsing only, no network. Both files are untrusted, so junk means "nothing found".

Sitemaps are read for their <loc> addresses only, with a pattern instead of an XML parser: no
entities, no external files, nothing for a hostile file to expand.
"""

import html
import re
import zlib
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from careeros_api.platform.net.fetch import USER_AGENT

MAX_LOCATIONS = 5_000  # per sitemap file; a careers site with more is read over several days
# A gzipped sitemap unpacked, at most; 5 000 links take about 1 MB, so more is padding or a bomb.
MAX_UNPACKED = 5_000_000
_GZIP = b"\x1f\x8b"
MAX_ROBOTS_LINES = 2_000
# Each pattern looks at one tag at a time, so a file is read in linear time.
_ROOT = re.compile(rb"<(urlset|sitemapindex)\b", re.I)
_LOC = re.compile(rb"<loc>\s*([^<]{1,2000}?)\s*</loc>", re.I)


@dataclass(frozen=True)
class Robots:
    """The site's rules for our user agent, and the sitemaps it lists on its own site."""

    parser: RobotFileParser | None
    sitemaps: tuple[str, ...] = field(default=())

    @classmethod
    def missing(cls) -> Robots:
        """No robots.txt (404): every page may be read, and no sitemap is known."""
        return cls(parser=None)

    def allows(self, url: str) -> bool:
        return self.parser is None or self.parser.can_fetch(USER_AGENT, url)

    def delay(self) -> float:
        """The Crawl-delay for our user agent, in seconds; 0 when none is set."""
        found = self.parser.crawl_delay(USER_AGENT) if self.parser else None
        try:
            seconds = float(found or 0)
        except ValueError:
            return 0.0
        return seconds if 0 < seconds < float("inf") else 0.0


def parse_robots(body: bytes, site: str) -> Robots:
    lines = body.decode("utf-8", errors="replace").splitlines()[:MAX_ROBOTS_LINES]
    parser = RobotFileParser()
    parser.parse(lines)
    listed = parser.site_maps() or []
    return Robots(parser, tuple(dict.fromkeys(u for u in listed if _on_site(u, site))))


def unpack(body: bytes) -> tuple[bytes, bool]:
    """A sitemap as XML, and whether all of it is there. A gzipped one (sitemap.xml.gz) is unpacked
    up to MAX_UNPACKED and no further; a broken one is junk and not whole, so a read that met it
    never expires jobs. Anything else is returned as it is."""
    if not body.startswith(_GZIP):
        return body, True
    try:
        xml = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body, MAX_UNPACKED + 1)
    except zlib.error:
        return b"", False
    return xml[:MAX_UNPACKED], len(xml) <= MAX_UNPACKED


def parse_sitemap(body: bytes, site: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(page addresses, child sitemap addresses), each on the site itself and https only. The root
    element says which: a <urlset> lists pages, a <sitemapindex> lists sitemaps. A file with
    both, or neither, is junk."""
    roots = {found[1].lower() for found in _ROOT.finditer(body)}
    if len(roots) != 1:
        return (), ()
    found: list[str] = []
    for loc in _LOC.finditer(body):
        if len(found) >= MAX_LOCATIONS:
            break
        url = html.unescape(loc[1].decode("utf-8", errors="replace")).strip()
        if _on_site(url, site):
            found.append(url)
    unique = tuple(dict.fromkeys(found))
    return ((), unique) if roots == {b"sitemapindex"} else (unique, ())


def _on_site(url: str, site: str) -> bool:
    try:
        parts, home = urlsplit(url), urlsplit(site)
        port = parts.port
    except ValueError:
        return False
    return (
        port is None
        and parts.scheme == "https"
        and (parts.hostname or "").lower() == (home.hostname or "").lower()
        and not parts.username
        and not any(char <= " " or char == "\\" for char in url)
    )

"""Board readers, one per ATS. A link like https://jobs.lever.co/example becomes (reader, slug).

Workday hosts differ per company (acme.wd5.myworkdayjobs.com), so its slug is "acme/wd5/<site>".
"""

import re
from urllib.parse import urlsplit

from careeros_api.sources.readers import ashby, greenhouse, lever, workday
from careeros_api.sources.readers.common import BadExtractionError, Reader

READERS: dict[str, Reader] = {
    r.name: r for r in (greenhouse.READER, lever.READER, ashby.READER, workday.READER)
}

_BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
}
_WORKDAY_HOSTS = ".myworkdayjobs.com"  # <tenant>.wd<N>.myworkdayjobs.com, checked in workday.py
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")  # never ".." or "."


_BOARD_PAGES = {
    "greenhouse": "https://boards.greenhouse.io",
    "lever": "https://jobs.lever.co",
    "ashby": "https://jobs.ashbyhq.com",
}


def board_url(reader: str, slug: str) -> str:
    """The one stored form of a board link."""
    if reader == "workday":
        return workday.board_url(slug)
    return f"{_BOARD_PAGES[reader]}/{slug}"


def parse_board_url(url: str) -> tuple[Reader, str]:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    path = parts.path.strip("/").split("/")
    reader: str | None
    slug: str | None
    if host.endswith(_WORKDAY_HOSTS):
        reader, slug = "workday", workday.slug_for(host, path)
    else:
        reader, slug = _BOARD_HOSTS.get(host), path[0] if _SLUG.match(path[0]) else None
    if parts.scheme != "https" or parts.port or parts.username or not reader or not slug:
        raise ValueError("Not a Greenhouse, Lever, Ashby or Workday board link")
    return READERS[reader], slug


__all__ = ["READERS", "BadExtractionError", "Reader", "board_url", "parse_board_url"]

"""Board readers, one per ATS. A link like https://jobs.lever.co/example becomes (reader, slug)."""

import re
from urllib.parse import urlsplit

from careeros_api.sources.readers import ashby, greenhouse, lever
from careeros_api.sources.readers.common import BadExtractionError, Reader

READERS: dict[str, Reader] = {r.name: r for r in (greenhouse.READER, lever.READER, ashby.READER)}

_BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
}
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")  # never ".." or "."


_BOARD_PAGES = {
    "greenhouse": "https://boards.greenhouse.io",
    "lever": "https://jobs.lever.co",
    "ashby": "https://jobs.ashbyhq.com",
}


def board_url(reader: str, slug: str) -> str:
    """The one stored form of a board link."""
    return f"{_BOARD_PAGES[reader]}/{slug}"


def parse_board_url(url: str) -> tuple[Reader, str]:
    parts = urlsplit(url.strip())
    reader = _BOARD_HOSTS.get((parts.hostname or "").lower())
    slug = parts.path.strip("/").split("/")[0] if parts.path else ""
    if (
        parts.scheme != "https"
        or parts.port
        or parts.username
        or not reader
        or not _SLUG.match(slug)
    ):
        raise ValueError("Not a Greenhouse, Lever or Ashby board link")
    return READERS[reader], slug


__all__ = ["READERS", "BadExtractionError", "Reader", "board_url", "parse_board_url"]

"""Board readers, one per ATS. A link like https://jobs.lever.co/example becomes (reader, slug).

Workday hosts differ per company (acme.wd5.myworkdayjobs.com), so its slug is "acme/wd5/<site>";
Recruitee's too (acme.recruitee.com), with the slug "acme".
"""

import re
from urllib.parse import urlsplit

from careeros_api.sources.readers import (
    ashby,
    greenhouse,
    lever,
    recruitee,
    smartrecruiters,
    workable,
    workday,
)
from careeros_api.sources.readers.common import BadExtractionError, Reader

READERS: dict[str, Reader] = {
    r.name: r
    for r in (
        greenhouse.READER,
        lever.READER,
        ashby.READER,
        workday.READER,
        workable.READER,
        recruitee.READER,
        smartrecruiters.READER,
    )
}

_BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "apply.workable.com": "workable",
    "jobs.smartrecruiters.com": "smartrecruiters",
    "careers.smartrecruiters.com": "smartrecruiters",
}
_WORKDAY_HOSTS = ".myworkdayjobs.com"  # <tenant>.wd<N>.myworkdayjobs.com, checked in workday.py
# A link on one of the ATS sites above: what board suggestions look for (case is ignored).
BOARD_LINK_PATTERN = (
    r"^https://(?:"
    + "|".join(re.escape(host) for host in _BOARD_HOSTS)
    + r"|[a-z0-9-]+\.recruitee\.com|[a-z0-9-]+\.wd[0-9]+\.myworkdayjobs\.com)(?:[/?#]|$)"
)
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")  # never ".." or "."


_BOARD_PAGES = {
    "greenhouse": "https://boards.greenhouse.io",
    "lever": "https://jobs.lever.co",
    "ashby": "https://jobs.ashbyhq.com",
    "workable": "https://apply.workable.com",
    "smartrecruiters": "https://careers.smartrecruiters.com",
}


def board_url(reader: str, slug: str) -> str:
    """The one stored form of a board link."""
    if reader == "workday":
        return workday.board_url(slug)
    if reader == "recruitee":
        return recruitee.board_url(slug)
    return f"{_BOARD_PAGES[reader]}/{slug}"


def parse_board_url(url: str) -> tuple[Reader, str]:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    path = parts.path.strip("/").split("/")
    reader: str | None
    slug: str | None
    if host.endswith(_WORKDAY_HOSTS):
        reader, slug = "workday", workday.slug_for(host, path)
    elif host.endswith(recruitee.DOMAIN):
        reader, slug = "recruitee", recruitee.slug_for(host)
    else:
        reader, slug = _BOARD_HOSTS.get(host), path[0] if _SLUG.match(path[0]) else None
        if reader == "workable" and slug in workable.NOT_ACCOUNTS:
            slug = None
    if parts.scheme != "https" or parts.port or parts.username or not reader or not slug:
        raise ValueError(
            "Not a Greenhouse, Lever, Ashby, Workable, Recruitee, SmartRecruiters or Workday"
            " board link"
        )
    return READERS[reader], slug


__all__ = [
    "BOARD_LINK_PATTERN",
    "READERS",
    "BadExtractionError",
    "Reader",
    "board_url",
    "parse_board_url",
]

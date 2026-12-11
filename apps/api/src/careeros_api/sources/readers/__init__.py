"""Board readers, one per ATS. A link like https://jobs.lever.co/example becomes (reader, slug).

Workday hosts differ per company (acme.wd5.myworkdayjobs.com), so its slug is "acme/wd5/<site>";
Recruitee's too (acme.recruitee.com), with the slug "acme"; Oracle Recruiting Cloud's
(acme.fa.us2.oraclecloud.com, site CX_1) has the slug "acme/us2/CX_1".
"""

import re
from collections.abc import Callable
from urllib.parse import urlsplit

from careeros_api.sources.readers import (
    ashby,
    breezy,
    bullhorn,
    careers_site,
    dice,
    feeds,
    gem,
    greenhouse,
    himalayas,
    jobicy,
    lever,
    oracle,
    recruitee,
    remoteok,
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
        gem.READER,
        workday.READER,
        oracle.READER,
        workable.READER,
        recruitee.READER,
        breezy.READER,
        smartrecruiters.READER,
        careers_site.READER,
        careers_site.TEXT_READER,
        feeds.READER,
        bullhorn.READER,
        jobicy.READER,
        himalayas.READER,
        remoteok.READER,
        dice.READER,
    )
}

_BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    gem.HOST: "gem",
    "apply.workable.com": "workable",
    "jobs.smartrecruiters.com": "smartrecruiters",
    "careers.smartrecruiters.com": "smartrecruiters",
}
_WORKDAY_HOSTS = ".myworkdayjobs.com"  # <tenant>.wd<N>.myworkdayjobs.com, checked in workday.py
# A link on one of the ATS sites above: what board suggestions look for (case is ignored).
BOARD_LINK_PATTERN = (
    r"^https://(?:"
    + "|".join(re.escape(host) for host in _BOARD_HOSTS)
    + r"|[a-z0-9-]+\.recruitee\.com|[a-z0-9-]+\.breezy\.hr"
    + r"|[a-z0-9-]+\.wd[0-9]+\.myworkdayjobs\.com)(?:[/?#]|$)"
)
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")  # never ".." or "."


_BOARD_PAGES = {
    "greenhouse": "https://boards.greenhouse.io",
    "lever": "https://jobs.lever.co",
    "ashby": "https://jobs.ashbyhq.com",
    "workable": "https://apply.workable.com",
    "smartrecruiters": "https://careers.smartrecruiters.com",
}


# Readers whose stored board link is built by the reader itself.
_OWN_URLS: dict[str, Callable[[str], str]] = {
    "workday": workday.board_url,
    "recruitee": recruitee.board_url,
    "breezy": breezy.board_url,
    "oracle": oracle.board_url,
    "gem": gem.board_url,
    jobicy.NAME: jobicy.board_url,
    himalayas.NAME: himalayas.board_url,
    remoteok.NAME: remoteok.board_url,
    dice.NAME: dice.board_url,
}


def board_url(reader: str, slug: str) -> str:
    """The one stored form of a board link."""
    if reader in (*careers_site.SITE_READERS, feeds.NAME, bullhorn.NAME):
        return slug  # the site root or the feed address itself
    own = _OWN_URLS.get(reader)
    return own(slug) if own else f"{_BOARD_PAGES[reader]}/{slug}"


def parse_board_url(url: str) -> tuple[Reader, str]:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    path = parts.path.strip("/").split("/")
    reader: str | None
    slug: str | None
    if host.endswith(_WORKDAY_HOSTS):
        reader, slug = "workday", workday.slug_for(host, path)
    elif host.endswith(oracle.DOMAIN):
        reader, slug = "oracle", oracle.slug_for(host, path)
    elif host.endswith(recruitee.DOMAIN):
        reader, slug = "recruitee", recruitee.slug_for(host)
    elif host.endswith(breezy.DOMAIN):
        reader, slug = "breezy", breezy.slug_for(host)
    elif oracle.is_career_site_path(path):  # an Oracle career site on the company's own host
        reader, slug = "oracle", oracle.slug_for(host, path)
    else:
        reader, slug = _BOARD_HOSTS.get(host), path[0] if _SLUG.match(path[0]) else None
        if reader == "workable" and slug in workable.NOT_ACCOUNTS:
            slug = None
    if parts.scheme != "https" or parts.port or parts.username or not reader or not slug:
        raise ValueError(
            "Not a Greenhouse, Lever, Ashby, Gem, Workable, Recruitee, Breezy, SmartRecruiters,"
            " Workday or Oracle Recruiting Cloud board link"
        )
    return READERS[reader], slug


# Boards that are never guessed from a link: their reader comes from the stored or chosen name.
CHOSEN_READERS = (
    careers_site.NAME,
    careers_site.TEXT_NAME,
    feeds.NAME,
    bullhorn.NAME,
    jobicy.NAME,
    himalayas.NAME,
    remoteok.NAME,
    dice.NAME,
)


def reader_for_board(reader: str, url: str) -> tuple[Reader, str]:
    """The reader and slug of a stored board."""
    if reader == careers_site.NAME:
        return careers_site.READER, careers_site.site_root(url)
    if reader == careers_site.TEXT_NAME:
        return careers_site.TEXT_READER, careers_site.site_root(url)
    if reader == feeds.NAME:
        return feeds.READER, feeds.feed_address(url)
    if reader == bullhorn.NAME:
        return bullhorn.READER, bullhorn.portal_address(url)
    if reader == jobicy.NAME:
        return jobicy.READER, jobicy.area(url)
    if reader == himalayas.NAME:
        return himalayas.READER, himalayas.search_of(url)
    if reader == remoteok.NAME:
        return remoteok.READER, remoteok.tag_of(url)
    if reader == dice.NAME:
        return dice.READER, dice.search_of(url)
    return parse_board_url(url)


__all__ = [
    "BOARD_LINK_PATTERN",
    "CHOSEN_READERS",
    "READERS",
    "BadExtractionError",
    "Reader",
    "board_url",
    "parse_board_url",
    "reader_for_board",
]

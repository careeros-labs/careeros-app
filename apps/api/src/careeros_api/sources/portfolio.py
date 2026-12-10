"""Finding the public ATS board of each company on a portfolio list (plan row C10, "companies
first"). A portfolio is only a list of company names: CareerOS never reads a VC's own job board.
For each name it asks the public job-board APIs we already read whether a board answers under the
name's likely slugs. Nothing is added here; an operator reviews the result and adds it with
add-boards. A guess is never called a match: only Greenhouse gives the board's company name, so a
Lever or Ashby board answering to the slug is for a person to check. Answers are untrusted data.
"""

import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx2

from careeros_api.platform.errors import AppError
from careeros_api.sources.readers.common import BoardReadError, Fetch, ReadBudgetSpentError

Match = Literal["same", "other", "unknown", "unchecked"]

# A legal ending is not part of the name people know: "Example Bank, Inc." is "Example Bank".
_ENDINGS = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|co|company|plc|gmbh|pbc)\b"
)
_WORDS = re.compile(r"[a-z0-9]+")
MAX_NAME = 200


@dataclass(frozen=True)
class Found:
    company: str
    url: str  # the board link add-boards takes
    reader: str
    board_name: str | None
    match: Match


@dataclass(frozen=True)
class Site:
    reader: str
    ask: Callable[[str], str]  # the API address for a slug
    board: Callable[[str], str]  # the board link for a slug
    name: Callable[[object], str | None] | None  # the company name in its answer, if it has one


def _greenhouse_name(data: object) -> str | None:
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str):
        return None
    # The name is printed to an operator's terminal, so control characters never get through.
    name = "".join(ch for ch in name if ch.isprintable()).strip()[:MAX_NAME].strip()
    return name or None


SITES = (
    Site(
        "greenhouse",
        lambda slug: f"https://boards-api.greenhouse.io/v1/boards/{quote(slug, safe='')}",
        lambda slug: f"https://boards.greenhouse.io/{slug}",
        _greenhouse_name,
    ),
    Site(
        "lever",
        lambda slug: f"https://api.lever.co/v0/postings/{quote(slug, safe='')}?mode=json&limit=1",
        lambda slug: f"https://jobs.lever.co/{slug}",
        None,
    ),
    Site(
        "ashby",
        lambda slug: f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug, safe='')}",
        lambda slug: f"https://jobs.ashbyhq.com/{slug}",
        None,
    ),
)
_LISTS = {"lever": list, "ashby": dict}  # what a real board answer is, for sites without a name


def slugs(company: str) -> list[str]:
    """The likely board slugs: the name's words run together, then joined by hyphens."""
    words = _words(company)
    if not words:
        return []
    return list(dict.fromkeys(["".join(words), "-".join(words)]))


def same_company(ours: str, theirs: str) -> bool:
    """The same name once case, punctuation and a legal ending are set aside."""
    return bool(_words(theirs)) and _words(ours) == _words(theirs)


def _words(name: str) -> list[str]:
    return _WORDS.findall(_ENDINGS.sub(" ", name.casefold()))


async def find(fetch: Fetch, company: str, known: frozenset[str] = frozenset()) -> list[Found]:
    """Per site, the first slug that answers: a board (with how sure we are) or a failed check.
    A site where we already read one of the name's boards is not asked."""
    found: list[Found] = []
    for site in SITES:
        names = slugs(company)
        if any(site.board(slug) in known for slug in names):
            continue
        for slug in names:
            result = await _ask(fetch, site, slug, company)
            if result is not None:
                found.append(result)
                break
    return found


async def _ask(fetch: Fetch, site: Site, slug: str, company: str) -> Found | None:
    try:
        body = await fetch("GET", site.ask(slug), None)
    except BoardReadError as exc:
        if exc.code == "http_404":
            return None
        return Found(company, site.board(slug), site.reader, None, "unchecked")
    except ReadBudgetSpentError, httpx2.TransportError, AppError:
        # A reset, a timeout or a refused address loses this one check, not the whole run.
        return Found(company, site.board(slug), site.reader, None, "unchecked")
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if site.name is None:
        if not isinstance(data, _LISTS[site.reader]):
            return None
        return Found(company, site.board(slug), site.reader, None, "unknown")
    name = site.name(data)
    if name is None:
        match: Match = "unknown"
    else:
        match = "same" if same_company(company, name) else "other"
    return Found(company, site.board(slug), site.reader, name, match)


def pack_and_report(found: list[Found]) -> tuple[list[dict[str, str]], list[str]]:
    """(a board pack of the boards named for the company, for add-boards; one plain line for each
    other board a person should look at). A name match goes in the pack only when no other site
    answered for that company: a second board can be the one in use (seen live 10 Dec)."""
    sites = Counter(f.company for f in found if f.match != "unchecked")
    sure = [f for f in found if f.match == "same" and sites[f.company] == 1]
    pack = [{"company": f.company, "url": f.url} for f in sure]
    report = [_line(f, sites[f.company]) for f in found if f not in sure]
    return pack, report


def _line(found: Found, sites: int) -> str:
    where = f"{found.company}: {found.url}"
    if found.match == "same":
        return (
            f"{where} is named for it, but another site answers too (an old board?); choose the"
            " one in use"
        )
    if found.match == "other":
        return f"{where} is named '{found.board_name}', so probably another company; not added"
    if found.match == "unknown":
        return (
            f"{where} answers, but the site gives no company name; check it is theirs before"
            " adding it"
        )
    return f"{where} could not be checked; try again later"


def company_names(rows: object) -> list[str]:
    """The names in a portfolio file: a JSON list of names, or of {"company": name} rows (a board
    pack works too). Anything else in it is left out."""
    if not isinstance(rows, list):
        return []
    names = [row.get("company") if isinstance(row, dict) else row for row in rows]
    return [name for name in names if isinstance(name, str)]

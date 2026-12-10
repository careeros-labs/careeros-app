"""Requisitions: copies of one real opening on several boards. Pure rules; the SQL is in repo.py.

Two public postings are one opening only with proof, written as keys they share:
- "req <employer> <id>": the same requisition id for the same employer. An agency's "end client: X"
  counts as employer X. A posting that states several ids proves nothing by them.
- "url <employer> <link>": the same page or apply link (cleaned) for the same employer.
- "post <ats>:<board>:<posting id>": the same ATS posting, read from a link.
Two postings on one board are always two openings. The same title, place or text alone never links:
at most a possible duplicate for a person to judge (not built). A posting that matches two
requisitions joins neither: we never guess.

Ported from the old CareerOS careeros/jobs/requisitions.py and its tests.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import UUID

from careeros_api.sources.readers import parse_board_url

COMPANY_SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp"}
# "Req ID 4521", "Requisition ID: R-12345", "Req #77", "Job Requisition ID JR-0042". A label is
# required and the value needs a digit. Every gap is bounded, so hostile text stays linear.
_REQ_ID = re.compile(
    r"\breq(?:uisition)?\b\.?\s{0,3}(?:id\b|#|no\.|number\b|:)\s{0,3}[:#]?\s{0,3}"
    r"([a-z]{0,5}[-_]?\d[a-z0-9_-]{0,30})",
    re.IGNORECASE,
)
_END_CLIENT = re.compile(
    r"\bend[ -]client\s{0,3}(?::|-|is)\s{0,3}([^.\n,;|<>]{2,60})", re.IGNORECASE
)
# The board's own posting id in a job link: Greenhouse /jobs/<digits>, Lever and Ashby /<uuid>.
_POSTING_ID = re.compile(
    r"(\d+)(?:-.*)?|([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", re.IGNORECASE
)
_MAX_LINK = 2048


def norm_company(name: str | None) -> str:
    """'Acme, Inc.' -> 'acme'."""
    words = re.sub(r"[^a-z0-9 ]+", " ", (name or "").casefold()).split()
    while words and words[-1] in COMPANY_SUFFIXES:
        words.pop()
    return " ".join(words)


def end_client(text: str | None) -> str | None:
    """'End client: Example Bank.' -> 'Example Bank'; None when the posting names none."""
    found = _END_CLIENT.search(text or "")
    return found[1].strip() if found else None


def norm_title(title: str | None) -> str:
    """'Python  Developer!' -> 'python developer'."""
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", (title or "").casefold()).split())


def req_ids(text: str | None) -> set[str]:
    """The requisition ids a posting states, upper-case."""
    return {m.upper() for m in _REQ_ID.findall(text or "")}


def canonical_url(url: str | None) -> str:
    """'https://www.x.com/jobs/7/?utm_source=a' -> 'x.com/jobs/7'; '' for a bare site link (every
    job of the site shares it) or something that is not a web link."""
    try:
        p = urlsplit((url or "").strip()[:_MAX_LINK])
        host = (p.hostname or "").removeprefix("www.")
    except ValueError:
        return ""
    path = p.path.rstrip("/")
    if p.scheme not in ("http", "https") or not host or not path:
        return ""
    kept = sorted((k, v) for k, v in parse_qsl(p.query) if not k.casefold().startswith("utm_"))
    return (host + path).casefold() + ("?" + urlencode(kept) if kept else "")


def posting_key(url: str | None) -> str:
    """'https://boards.greenhouse.io/acme/jobs/1' -> 'greenhouse:acme:1'; '' when it is not one
    posting on a board we know."""
    try:
        reader, slug = parse_board_url((url or "")[:_MAX_LINK])
    except ValueError:
        return ""
    if reader.name == "workday":  # its links carry no posting id we can trust
        return ""
    for part in urlsplit(url or "").path.strip("/").split("/")[1:]:
        m = _POSTING_ID.fullmatch(part)
        if m:
            return f"{reader.name}:{slug}:{m[1] or m[2]}".casefold()
    return ""


def proof_keys(company: str | None, url: str, apply_url: str | None, text: str) -> frozenset[str]:
    """The keys two postings must share to be one opening (see the module rules)."""
    employer = norm_company(company)
    employers = {employer, norm_company(end_client(text))} - {""}
    ids = req_ids(text)
    # Several ids: we cannot tell which opening it is, and using each would chain openings.
    keys = {f"req {e} {i}" for e in employers for i in ids} if len(ids) == 1 else set()
    for link in (url, apply_url):
        if posting_key(link):
            keys.add(f"post {posting_key(link)}")
        if employer and canonical_url(link):
            keys.add(f"url {employer} {canonical_url(link)}")
    return frozenset(keys)


@dataclass(frozen=True)
class Copy:
    """One public posting as the linker sees it: its board and its proof keys."""

    board: UUID | None
    keys: frozenset[str]


def evidence(a: Copy, b: Copy) -> str | None:
    """The proof that a and b are one opening, or None."""
    if a.board is not None and a.board == b.board:
        return None
    shared = a.keys & b.keys
    return min(shared) if shared else None


def pick(me: Copy, others: Iterable[tuple[UUID, Copy]]) -> UUID | None:
    """The one requisition `me` is proven to belong to, given (requisition id, posting) of its
    candidates' postings. None when there is none, or more than one, or the requisition already
    holds another posting from my board."""
    others = list(others)
    blocked = {r for r, other in others if me.board is not None and other.board == me.board}
    found = {r for r, other in others if evidence(me, other)} - blocked
    return found.pop() if len(found) == 1 else None

"""Requisitions: copies of one real opening on several boards. Pure rules; the SQL is in repo.py.

Two public postings are one opening only with proof, written as keys they share:
- "req <employer> <id>": the same requisition id for the same employer. An agency's "end client: X"
  counts as employer X. A posting that states several ids proves nothing by them.
- "url <employer> <link>": the same page or apply link (cleaned) for the same employer.
- "post <ats>:<board>:<posting id>": the same ATS posting, read from a link.
Two postings on one board are always two openings. The same title, place or text alone never links:
at most a possible duplicate for a person to judge (`similarity`). A posting that matches two
requisitions joins neither: we never guess.

Ported from the old CareerOS careeros/jobs/requisitions.py and its tests.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import UUID

from careeros_api.jobs.schemas import Pay
from careeros_api.sources.readers import parse_board_url

COMPANY_SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp"}
# "Req ID 4521", "Requisition ID: R-12345", "Req #77", "Job Requisition ID JR-0042". A label is
# required and the value needs a digit. Every gap is bounded, so hostile text stays linear.
_REQ_ID = re.compile(
    r"\breq(?:uisition)?\b\.?\s{0,3}(?:id\b|#|no\.|number\b|:)\s{0,3}[:#]?\s{0,3}"
    r"([a-z]{0,5}[-_]?\d[a-z0-9_-]{0,30})",
    re.IGNORECASE,
)
# "End client: X", "End client is X", "Direct client: X", and "Client: X" only at the start of a
# line ("Email client: Outlook" is a skill). A dot inside a name ("N.A") is kept.
_END_CLIENT = re.compile(
    r"(?:\b(?:end|direct)[ -]client\s{0,3}(?::|-|is)|^[ \t]{0,3}client\s{0,3}:)\s{0,3}"
    r"((?:[^.\n,;|<>]|\.(?=[a-z])){2,60})",
    re.IGNORECASE | re.MULTILINE,
)
# Words that hide the client instead of naming it (CO-RTR-03): never read as a name. A safe miss
# (a real name with one of these words) only keeps the "ask before any RTR" note.
_HIDDEN_CLIENT = re.compile(
    r"confidential|disclos|\bshar(?:e|ed|es|ing)\b|\bnda\b|\bprivate\b|withheld|\btb[ad]\b"
    r"|\blater\b|\bupon\b|cannot|can'?t|will be|to be\b|fortune[\s-]*\d+|\bdirect client\b|:"
    r"|^(?:a|an|one of|some|our|top|leading|major|big)\b",
    re.IGNORECASE,
)
_NOT_NAMES = {"n/a", "na", "tbd", "tba", "none", "unknown", "not applicable", "various", "multiple"}
# A sector or field, not a company.
_SECTORS = re.compile(
    r"^(?:banking|healthcare|health care|finance|financial(?: services)?|retail|insurance"
    r"|telecom(?:munications)?|pharma(?:ceutical)?s?|government|public sector|energy|utilities"
    r"|manufacturing|technology|automotive|media|education)$|\b(?:domain|sector|industry)$",
    re.IGNORECASE,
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
    said = end_client_said(text)
    return said[0] if said else None


def end_client_said(text: str | None) -> tuple[str, str] | None:
    """(the end client, the posting's words that name it), or None."""
    found = _END_CLIENT.search(text or "")
    if not found:
        return None
    name = found[1].strip()
    if name.casefold() in _NOT_NAMES or _HIDDEN_CLIENT.search(name) or _SECTORS.search(name):
        return None
    return name, " ".join(found[0].split()).rstrip(" .,;")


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


# CO-ING-13: one opening from several vendors, scored without AI. A score only suggests;
# auto-merge needs proof (above) or a bar measured at >= 0.97 precision on labelled pairs (none).
BLOCK_DAYS = 60
SUGGEST_AT = 0.85
WEIGHTS = {"title": 0.3, "skills": 0.3, "place": 0.2, "pay": 0.2}
_MIN_KNOWN = 0.5  # parts both sides state, by weight: title + city alone (0.5) is too little
_SHORT_WORDS = {"sr": "senior", "jr": "junior"}
_RATE_SLACK = Decimal("1.1")  # vendors mark one client rate up or down by about 10%


@dataclass(frozen=True)
class Opening:
    """One posting as the scorer sees it. employer is the end client when the posting names one."""

    employer: str
    title: str
    skills: frozenset[str]
    place: str
    pay: tuple[Decimal, Decimal] | None  # hourly low, high
    first_seen: datetime
    ids: frozenset[str]


def opening(
    company: str | None,
    text: str,
    title: str | None,
    place: str | None,
    pay: Pay | None,
    skills: Iterable[str],
    first_seen: datetime,
) -> Opening:
    words = [_SHORT_WORDS.get(w, w) for w in norm_title(title).split()]
    hourly = None
    if pay and pay.period == "hour":
        low = pay.min if pay.min is not None else pay.max
        high = pay.max if pay.max is not None else pay.min
        if low is not None and high is not None and 0 < low <= high:
            hourly = (low, high)
    if first_seen.tzinfo is None:  # stored times are UTC; a bare one is read as UTC
        first_seen = first_seen.replace(tzinfo=UTC)
    return Opening(
        employer=norm_company(end_client(text) or company),
        title=" ".join(words),
        skills=frozenset(s.casefold() for s in skills),
        # shortcut: "Texas" and "TX" differ; reuse a state table when places come from many sources
        place=" ".join(re.sub(r"[^a-z0-9 ]+", " ", (place or "").casefold()).split()),
        pay=hourly,
        first_seen=first_seen,
        ids=frozenset(req_ids(text)),
    )


def similarity(a: Opening, b: Opening) -> float | None:
    """0..1, how alike two postings of one employer are; None when they are never compared: other
    employer, first seen over BLOCK_DAYS apart, different stated requisition ids (proven two), or
    too little that both state (the least: title and skills, or title, place and pay)."""
    if not a.employer or a.employer != b.employer:
        return None
    if abs(a.first_seen - b.first_seen) > timedelta(days=BLOCK_DAYS):
        return None
    if a.ids and b.ids and not a.ids & b.ids:
        return None
    # Only what both sides state counts: a vendor that leaves out the pay is not marked down.
    parts: dict[str, float] = {}
    if a.title and b.title:
        parts["title"] = _overlap(set(a.title.split()), set(b.title.split()))
    if a.skills and b.skills:
        parts["skills"] = _overlap(a.skills, b.skills)
    if a.place and b.place:
        parts["place"] = float(a.place == b.place)
    if a.pay and b.pay:
        parts["pay"] = float(_rates_meet(a.pay, b.pay))
    known = sum(WEIGHTS[k] for k in parts)
    if "title" not in parts or known <= _MIN_KNOWN:
        return None
    return round(sum(WEIGHTS[k] * v for k, v in parts.items()) / known, 3)


def _overlap(a: set[str] | frozenset[str], b: set[str] | frozenset[str]) -> float:
    return len(a & b) / len(a | b)


def _rates_meet(a: tuple[Decimal, Decimal], b: tuple[Decimal, Decimal]) -> bool:
    return a[0] <= b[1] * _RATE_SLACK and b[0] <= a[1] * _RATE_SLACK

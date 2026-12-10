# Rules and test sentences ported from the old CareerOS discovery.py.
"""Who may be hired, as the posting says it: citizenship, visa sponsorship, security clearance and
export control. Each answer quotes the posting; when nothing is said the answer is unknown."""

import json
import re
from functools import cache
from itertools import islice
from pathlib import Path
from typing import Any

from careeros_api.jobs.text import any_phrase, clip

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "work_authorization.json"
UNKNOWN: dict[str, Any] = {"value": "unknown"}
# Read at most this far on each side of a mention: a real sentence or line is shorter, and a
# hostile posting with one endless "sentence" then costs linear time, not quadratic.
_REACH = 500
# A real posting names each limit a few times; past this many mentions the rest is noise.
_MAX_MENTIONS = 50

# Citizenship limits who may be hired; "US only" is about location and is not read here.
_CIT = r"(?:usc|u\.?s\.? citizens?|citizens?)"
_GC = r"(?:gc(?: holders?)?|green[ -]?cards?(?: holders?)?|(?:lawful )?permanent residents?|lprs?)"
_OR = r"\s*(?:/|,|&|\bor\b|\band\b)\s*"
_ANY = "(?:" + _CIT + "|" + _GC + ")"
# Bounded so a list repeated thousands of times is not re-read from every item.
_LIST = _ANY + "(?:" + _OR + _ANY + "){0,8}"
# A "U.S. person" is a citizen, green card holder, refugee or asylee (export-control wording).
_PERSON = r"(?:us|u\.s\.) persons?\b(?! or (?:eligible|able) to obtain)"
# "GC/USC/H-1B" or "USC or GC preferred" welcomes people; it does not limit hiring.
_OTHER_VISA = (
    r"(?!" + _OR + r"(?:h-?\d\w*|ead|tn|opt|any)\b)"
    r"(?![^.;\n]{0,30}\b(?:preferred|encouraged|welcome)\b)"
)
_CITIZENSHIP = re.compile(
    "|".join(
        (
            rf"\bonly\s+{_LIST}\b{_OTHER_VISA}",
            rf"\b{_LIST}\s+only\b",
            rf"\b(?:{_GC}{_OR}{_CIT}|{_CIT}{_OR}{_GC})\b{_OTHER_VISA}",
            rf"\bmust be (?:an?\s+)?(?:us |u\.s\. )?{_CIT}(?:{_OR}(?:an?\s+)?{_GC})?\b",
            r"\b(?:us|u\.s\.) citizenship (?:is\s+)?required\b",
            r"\brequires? (?:us|u\.s\.) citizenship\b",
            rf"\bmust (?:be|qualify as) (?:an?\s+)?{_PERSON}",
            rf"\b{_PERSON}\s+only\b",
            rf"\b(?:only|limited to|restricted to|open only to|available only to)\s+{_PERSON}",
        )
    ),
    re.IGNORECASE,
)
_PERSON_WORDS = re.compile(_PERSON, re.IGNORECASE)
_GC_WORDS = re.compile(_GC, re.IGNORECASE)
# A vendor's open list ("Visa: GC, USC, H4 EAD, TN") names who may apply; it does not limit it.
_OPEN_LIST = re.compile(
    r"\b(?:h-?\d\w*|(?:gc|h-?4|l-?2)?[ -]?ead|tn|opt|cpt|stem opt|all visas?|any visas?)\b",
    re.IGNORECASE,
)
_LIMIT_WORD = re.compile(r"\b(?:only|must|required|requires?|limited|restricted)\b", re.IGNORECASE)

# Sponsorship. A "no" may come a few kind words before it ("No current or future H-1B ...").
_NEG = (
    r"(?:no|not|never|unable to|not able to|cannot|can ?not|can't|will not|won't|does not|doesn't"
    r"|do not|don't|is not|isn't|are not|aren't)\s+(?:be\s+able\s+to\s+)?"
)
_SPONSOR = re.compile(
    r"\b(?:(?:visa|h-?1b) sponsorship (?:is )?(?:available|offered|provided)|will sponsor"
    r"|we (?:also )?sponsor (?:h-?1b|visas?)|sponsorship (?:is )?available)\b",
    re.IGNORECASE,
)
# An H-1B transfer taken in any wording is a yes beside a refusal of new visas, so the answer is
# unclear: "H-1B; transfers welcome", "we do H-1B transfers", "can transfer H-1B", "except for H-1B
# transfers", "H1B transfers only", "Transfers of H1B are welcome". A transfer with no visa word
# near it ("Data transfers welcome") is not about visas.
_VISA = r"(?:h-?1-?bs?|visas?)"
_TRANSFER_OK = re.compile(
    rf"\b{_VISA}\b[^.\n]{{0,40}}?\btransfers?\b(?:\s+(?:candidates?|applicants?))?\s+(?:are\s+|is\s+)?"
    r"(?:welcome|accepted|ok|okay|considered|possible|supported|only)\b"
    rf"|\b(?:we|will|can)\s+(?:also\s+)?(?:do|accept|consider|support|take)\s+{_VISA}\s+transfers?\b"
    r"|\bcan\s+transfer\s+(?:an?\s+|your\s+|existing\s+)*h-?1-?b\b"
    rf"|\bexcept\s+(?:for\s+)?{_VISA}\s+transfers?\b"
    rf"|\btransfers?\s+of\s+{_VISA}\b[^.\n]{{0,20}}?\b(?:are\s+|is\s+)?"
    r"(?:welcome|accepted|ok|okay|considered|possible|supported)\b",
    re.IGNORECASE,
)
# "We do not require sponsorship letters" is not about visas.
_NOT_A_VISA = re.compile(r"\s+letters?\b", re.IGNORECASE)
# A bare "No H1B" refuses the transfer; beside "only GC and USC" it is that citizenship limit.
_NO_H1B = re.compile(r"\bno\s+h-?1bs?\b", re.IGNORECASE)
_CITIZENS = re.compile(rf"\b{_ANY}\b", re.IGNORECASE)
# "No sponsorship is needed for green card holders" is about them, not a refusal.
_FOR_SOMEONE = re.compile(
    r"\s+(?:is\s+|are\s+)?(?:needed|required)\s+(?:for|by|if)\b", re.IGNORECASE
)

_PREFERRED = re.compile(
    r"\b(?:preferred|a plus|nice to have|bonus|desired|desirable|helpful|an advantage"
    r"|not required but)\b",
    re.IGNORECASE,
)
_NOT_NEEDED = re.compile(
    r"\b(?:no|not|does not|doesn't|do not|don't)\s+(?:\w+\s+){0,2}"
    r"(?:require|required|need|needed)\b"
    r"|\bno (?:security )?clearance\b",
    re.IGNORECASE,
)
# "Preferred" counts only in the clearance's own clause: "TS/SCI required, polygraph preferred".
_CLAUSE_END = re.compile(
    r"[,)]|\s[-\N{EN DASH}]\s|\b(?:but|while|whereas|though|although)\b", re.IGNORECASE
)
_DASH = re.compile(r"\s[-\N{EN DASH}]\s")
_REQUIRED = re.compile(
    r"\b(?:(?<!not )(?<!n't )required|requires?|must|mandatory|necessary|needs?|able to obtain)\b",
    re.IGNORECASE,
)
_PREFERRED_HEADING = re.compile(_PREFERRED.pattern + r"[^.;:\n]{0,40}:", re.IGNORECASE)
_NO_EXPORT = re.compile(
    r"\b(?:do not|does not|don't|doesn't|never|no)\s+(?:\w+\s+){0,3}?(?:export|itar)", re.I
)


def work_authorization(text: str) -> dict[str, Any]:
    """General information from the posting text, never a legal judgement about the reader."""
    return {
        "citizenship": _citizenship(text),
        "sponsorship": _sponsorship(text),
        "clearance": _clearance(text),
        "export_control": _export_control(text),
    }


def _citizenship(text: str) -> dict[str, Any]:
    m = _citizen_match(text)
    if m is None:
        return UNKNOWN
    words = m[0]
    kind = (
        "us_person"
        if _PERSON_WORDS.search(words)
        else "usc_gc"
        if _GC_WORDS.search(words)
        else "usc"
    )
    return _fact(kind, _quote(text, m))


def _citizen_match(text: str) -> re.Match[str] | None:
    """The first wording that limits hiring. A list on a line that also names another visa
    (H-1B, EAD, TN, OPT) is an open list, unless the words themselves say only / must / required."""
    for m in islice(_CITIZENSHIP.finditer(text), _MAX_MENTIONS):
        start, end = _span(text, m, "\n")
        line = text[start:end]
        if _LIMIT_WORD.search(m[0]) or not _OPEN_LIST.search(line.replace(m[0], " ")):
            return m
    return None


def _sponsorship(text: str) -> dict[str, Any]:
    """offered, not_offered, or unclear when the posting says both."""
    rules = _rules()
    no = next(
        (
            m
            for m in rules["no_sponsor"].finditer(text)
            if not _FOR_SOMEONE.match(text, m.end()) and not _NOT_A_VISA.match(text, m.end())
        ),
        None,
    ) or next(
        (m for m in _NO_H1B.finditer(text) if not _CITIZENS.search(_sentence(text, m)[0])), None
    )
    rest = rules["no_sponsor"].sub(" ", text)
    yes_said = (
        _SPONSOR.search(rest) or rules["sponsor_offered"].search(rest) or _TRANSFER_OK.search(rest)
    )
    # Found with the "no" phrases blanked out, so look up the same words in the real text.
    yes = re.search(re.escape(yes_said[0]), text) if yes_said else None
    if no is None and yes is None:
        return UNKNOWN
    value = "unclear" if no and yes else "not_offered" if no else "offered"
    quotes = dict.fromkeys(_quote(text, m) for m in (yes, no) if m)
    return _fact(value, " … ".join(quotes))


def _clearance(text: str) -> dict[str, Any]:
    """Each clearance mention is read in its own clause. "Preferred" or "a plus" is never
    required; "ability to obtain" is required. One required mention wins over preferred ones."""
    rules = _rules()
    found = UNKNOWN
    for m in islice(rules["clearance"].finditer(text), _MAX_MENTIONS):
        said, at = _sentence(text, m)
        clause = _clause(said, m.start() - at, m.end() - at)
        level: str | None
        if _NOT_NEEDED.search(clause):
            level = (
                "preferred" if _PREFERRED.search(said) else None
            )  # "not required, but preferred"
        elif _REQUIRED.search(clause):
            level = "required"
        elif _PREFERRED.search(clause) or _PREFERRED_HEADING.search(said[: m.start() - at]):
            level = "preferred"
        else:
            level = "required"  # a "preferred" elsewhere in the sentence is about another item
        if level == "required":
            return _fact(level, clip(said, m.re.search(said)))
        if level and found is UNKNOWN:
            found = _fact(level, clip(said, m.re.search(said)))
    return found


def _clause(said: str, m_start: int, m_end: int) -> str:
    rules = _rules()
    cuts = [x.start() for x in _CLAUSE_END.finditer(said)]
    start = max((c for c in cuts if c < m_start), default=-1) + 1
    end = min((c for c in cuts if c >= m_end), default=len(said))
    clause = said[start:end]
    dash = _DASH.match(said, end)
    nxt = said[dash.end() :].lstrip() if dash else ""
    bare = not (_NOT_NEEDED.search(clause) or _REQUIRED.search(clause) or _PREFERRED.search(clause))
    if bare and rules["dash_level"].match(nxt):
        # "Secret clearance - preferred": the dash clause belongs to the clearance only when it
        # starts with a level word; in "Secret clearance - Python preferred" it is about Python.
        cut = _CLAUSE_END.search(nxt)
        clause += " " + nxt[: cut.start() if cut else len(nxt)]
        # "- preferred, required within 90 days": a later "required" with no clearance of its own
        # is about the same clearance.
        later = nxt[cut.end() :] if cut else ""
        stop = _CLAUSE_END.search(later)
        later = later[: stop.start() if stop else len(later)]
        if _REQUIRED.search(later) and not rules["clearance"].search(later):
            clause += " " + later
    return clause


def _export_control(text: str) -> dict[str, Any]:
    """A mention of export rules (ITAR, EAR) is something to ask about, never a limit by itself;
    only "U.S. persons only" limits hiring, and that is citizenship."""
    for m in islice(_rules()["export"].finditer(text), _MAX_MENTIONS):
        said, _ = _sentence(text, m)
        if not _NO_EXPORT.search(said):
            return _fact("mentioned", clip(said, m.re.search(said)))
    return UNKNOWN


def _fact(value: str, quote: str) -> dict[str, Any]:
    return {"value": value, "quote": quote, "source": "rules", "confidence": 0.9}


def _quote(text: str, m: re.Match[str]) -> str:
    said, _ = _sentence(text, m)
    return clip(said, m.re.search(said))


def _span(text: str, m: re.Match[str], stops: str) -> tuple[int, int]:
    """Where the piece of text around m begins and ends, cut at any of the stop characters."""
    low, high = max(0, m.start() - _REACH), min(len(text), m.end() + _REACH)
    start = max(low, *(text.rfind(ch, low, m.start()) + 1 for ch in stops))
    ends = [i for ch in stops if (i := text.find(ch, m.end(), high)) >= 0]
    return start, min(ends, default=high)


def _sentence(text: str, m: re.Match[str]) -> tuple[str, int]:
    """The sentence around m, split at "." ";" and new lines (as the old rules did, not at "?" or
    "!"), and where it starts in text."""
    start, end = _span(text, m, ".;\n")
    piece = text[start:end]
    return piece.strip(), start + len(piece) - len(piece.lstrip())


@cache  # the shipped file only, never per-user words, so one copy per process is safe
def _rules() -> dict[str, re.Pattern[str]]:
    data = json.loads(RULES_FILE.read_text())
    kind = "(?:(?:" + "|".join(re.escape(w) for w in data["sponsorship_kind_words"]) + r")\s+){0,4}"
    verbs = r"(?:provide|offer|offering|providing|need|require|support|qualify for|be eligible for"
    verbs += r"|eligible for|open to|be)"
    no_sponsor = re.compile(
        "|".join(
            (
                rf"\b{_NEG}(?:{verbs}\s+)?{kind}sponsor(?:ship|ing|s)?\b",
                rf"\bwithout\s+(?:requiring\s+|needing\s+|(?:the\s+)?need\s+(?:for|of)\s+)?{kind}"
                r"sponsorship\b",
                r"\bsponsorship\s+(?:is\s+|will\s+|are\s+|can\s+)?(?:not|never|won't|cannot)\s+"
                r"(?:be\s+)?(?:available|provided|offered|possible|supported)\b",
                rf"\bnot in a position to (?:offer |provide )?{kind}sponsor(?:ship)?\b",
                r"\bsponsorship\s*(?::|-|\N{EN DASH})\s*"
                r"(?:no|none|not available|not offered|not provided|unavailable|n/a)\b",
                r"\b(?:requir|need)(?:e|es|ing)?\s+(?:visa\s+|employer\s+)?sponsorship\b[^.;\n]{0,40}"
                r"\b(?:not be considered|not eligible|ineligible|cannot be considered)",
                any_phrase(data["no_sponsor_signs"]).pattern,
            )
        ),
        re.IGNORECASE,
    )
    return {
        "no_sponsor": no_sponsor,
        "sponsor_offered": any_phrase(data["sponsor_offered_signs"]),
        "clearance": any_phrase(data["clearance_signs"]),
        "dash_level": any_phrase(data["clearance_dash_levels"]),
        "export": any_phrase(data["export_control_signs"]),
    }

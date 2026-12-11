"""What a posting asks of the person, in its own words (CO-TAX-01): years of experience and the
least degree. Only a sentence that asks the candidate counts (a requirement word, or a line under a
"Requirements" heading), never one about the company or its people, "preferred" ones, or a degree
"or equivalent experience". When nothing is clearly asked the answer is unknown: a filter that
hides must fail safe, so unknown jobs stay in the list."""

import re
from collections.abc import Iterator
from itertools import islice
from typing import Any

from careeros_api.jobs.text import SENTENCES, clip

UNKNOWN: dict[str, Any] = {"value": "unknown"}
_MAX_SENTENCES = 2000  # a real posting is far shorter; a hostile one costs linear time
_MAX_YEARS = 40  # "100 years of Rust" is a typo or a joke, not a requirement

_OPTIONAL = re.compile(
    r"\b(?:preferred|prefer|a plus|nice to have|bonus|desired|desirable|an advantage|ideally)\b",
    re.IGNORECASE,
)
# The candidate is asked: a requirement word in the sentence itself.
_ASKS = re.compile(
    r"\b(?:required|requires?|requirements?|must|needs?|needed|minimum|qualifications?|at least"
    r"|you (?:have|bring|possess|will have|should have)|you(?:'|\u2019)ll have)\b",
    re.IGNORECASE,
)
# A heading line: a short piece such as "Requirements:" or "What you bring" opens a list of asks;
# "About us" or "Benefits" closes it.
_ASK_HEADING = re.compile(
    r"^\W*(?:requirements?|qualifications?|what you(?:'|\u2019)?(?:ll)? (?:bring|have|need)"
    r"|must[- ]haves?|minimum qualifications?|basic qualifications?)\W*$",
    re.IGNORECASE,
)
_OTHER_HEADING = re.compile(
    r"^\W*(?:about\b[^.]{0,40}|benefits|perks|what we offer|who we are|why\b[^.]{0,40}"
    r"|responsibilities|the role|overview|company|our\b[^.]{0,40}|[\w &/'\u2019-]{3,40}:)\W*$",
    re.IGNORECASE,
)
# About the company or its people, never the candidate.
_COMPANY = re.compile(
    r"\b(?:our|we|we(?:'|\u2019)re|we(?:'|\u2019)ve|founded|the company|company has|the team"
    r"|team has)\b",
    re.IGNORECASE,
)
# A degree that experience can replace is no hard requirement.
_OR_EQUIVALENT = re.compile(
    r"\bor\s+(?:an?\s+)?(?:equivalent|related|relevant|comparable|similar|combination)\b"
    r"|\bin lieu\b|\bequivalent (?:work )?experience\b",
    re.IGNORECASE,
)
# "5+ years of ... experience", "4+ years of SQL", "3-5 years' experience".
_YEARS = re.compile(
    r"\b(\d{1,2})\s*\+?(?:\s*(?:-|\u2013|to)\s*\d{1,2}\s*\+?)?\s*(?:or more\s+)?years?['\u2019]?s?"
    r"(?:\s+(?:of\s+)?(?:[\w/&,+#.-]+\s+){0,5}?experience|\s+of\s+\w)",
    re.IGNORECASE,
)
# Lowest first: a posting that names two ("Bachelor's or Master's") asks for the lower one.
# The short forms are capitals only: "MS Office" is not a master's degree.
_DEGREES = (
    ("high_school", re.compile(r"\bhigh school\b|\bGED\b|\bsecondary school diploma\b", re.I)),
    ("associate", re.compile(r"\bassociate(?:'|\u2019)?s?\s+degree\b", re.I)),
    ("bachelor", re.compile(r"\bbachelor(?:'|\u2019)?s?\b|\bundergraduate degree\b", re.I)),
    ("bachelor", re.compile(r"\bB\.S\.|\bBSc\b|\bBS\b(?=\s+(?:in|degree)\b)")),
    (
        "master",
        re.compile(
            r"\bmaster(?:'|\u2019)s\b|\bmasters degree\b|\bmaster of (?:science|arts)\b", re.I
        ),
    ),
    ("master", re.compile(r"\bMBA\b|\bM\.S\.|\bMSc\b")),
    ("doctorate", re.compile(r"\bph\.?d\b|\bdoctorate\b|\bdoctoral degree\b", re.I)),
)


def _fact(value: Any, sentence: str, m: re.Match[str]) -> dict[str, Any]:
    quote = clip(sentence.strip(), m)
    return {"value": value, "quote": quote, "source": "rules", "confidence": 0.9}


def _asking(text: str) -> Iterator[str]:
    """The pieces of text that ask the candidate for something, one at a time."""
    under_heading = False
    for sentence in islice(SENTENCES.split(text), _MAX_SENTENCES):
        for piece in sentence.split(";"):
            if _ASK_HEADING.match(piece):
                under_heading = True
            elif _OTHER_HEADING.match(piece) and not _ASKS.search(piece):
                under_heading = False
            elif (under_heading or _ASKS.search(piece)) and not (
                _COMPANY.search(piece) or _OPTIONAL.search(piece)
            ):
                yield piece


def years_experience(text: str) -> dict[str, Any]:
    """The smallest number of years any asking sentence names (3-5 years is 3)."""
    best: dict[str, Any] = UNKNOWN
    for piece in _asking(text):
        m = _YEARS.search(piece)
        if m and int(m[1]) <= _MAX_YEARS and (best is UNKNOWN or int(m[1]) < best["value"]):
            best = _fact(int(m[1]), piece, m)
    return best


def education(text: str) -> dict[str, Any]:
    """The lowest degree named in the first asking sentence that names one and needs it."""
    for piece in _asking(text):
        if _OR_EQUIVALENT.search(piece):
            continue
        for value, pattern in _DEGREES:
            if m := pattern.search(piece):
                return _fact(value, piece, m)
    return UNKNOWN

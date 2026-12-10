"""Who a posting welcomes, in its own words (CO-SRCH-02 chips New grad, OPT/CPT OK, Non-profit).
The first sentence that names it decides: yes, or no when that sentence says not ("no OPT or
CPT", "not a new grad role"). Unknown when nothing is said. General information from the posting,
never a judgement about the reader."""

import re
from itertools import islice
from typing import Any

from careeros_api.jobs.text import SENTENCES, clip

UNKNOWN: dict[str, Any] = {"value": "unknown"}
_MAX_SENTENCES = 2000  # a real posting is far shorter; a hostile one costs linear time

_NEW_GRAD = re.compile(
    r"\b(?:new|recent|university|college)[ -]grad(?:uate)?s?\b|\bclass of 20\d\d\b"
    r"|\bgraduating (?:in|by) (?:\w+ )?20\d\d\b|\bearly[- ]career program\b",
    re.IGNORECASE,
)
# Capitals only: "opt in" and "opt for" are plain English, OPT and CPT are student work permits.
_OPT_CPT = re.compile(r"\b(?:OPT|CPT)\b")
# The employer itself: "nonprofits" (clients) and "nonprofit experience" say nothing about it.
_NONPROFIT = re.compile(
    r"\b(?:non-?profit|not-for-profit)\s+(?:organi[sz]ation|employer|agency|hospital"
    r"|health system|institution|university|college|research institute)\b"
    r"|\b501\s?\(c\)\s?\(3\)|\bcap[- ]exempt\b",
    re.IGNORECASE,
)
_NOT_BEFORE = re.compile(
    r"\b(?:no|not|never|cannot|can ?not|can't|unable to|won't|will not|do not|does not|don't"
    r"|doesn't)\b[^.;\n]{0,40}$",
    re.IGNORECASE,
)
_NOT_AFTER = re.compile(
    r"^[^.;\n]{0,40}?\b(?:(?:are|is)?\s*not (?:accepted|eligible|considered|allowed|supported)"
    r"|need not apply|ineligible|cannot be (?:accepted|considered))\b",
    re.IGNORECASE,
)


def audience(title: str, text: str) -> dict[str, dict[str, Any]]:
    return {
        "new_grad": _said(_NEW_GRAD, f"{title}\n{text}"),
        "opt_cpt": _said(_OPT_CPT, text),
        "nonprofit": _said(_NONPROFIT, text),
    }


def _said(pattern: re.Pattern[str], text: str) -> dict[str, Any]:
    for sentence in islice(SENTENCES.split(text), _MAX_SENTENCES):
        if m := pattern.search(sentence):
            refused = _NOT_BEFORE.search(sentence[: m.start()]) or _NOT_AFTER.search(
                sentence[m.end() :]
            )
            quote = clip(sentence.strip(), pattern.search(sentence.strip()))
            return {
                "value": "no" if refused else "yes",
                "quote": quote,
                "source": "rules",
                "confidence": 0.9,
            }
    return UNKNOWN

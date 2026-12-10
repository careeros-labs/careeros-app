"""Who a posting welcomes, in its own words (CO-SRCH-02 chips New grad, OPT/CPT OK, Non-profit).
The first sentence that names it decides: yes, or no when that sentence says not ("no OPT or
CPT", "not a new grad role"). Unknown when nothing is said. General information from the posting,
never a judgement about the reader. When unsure the answer is unknown: a wrong yes is worse."""

import re
from itertools import islice
from typing import Any

from careeros_api.jobs.text import SENTENCES, clip

UNKNOWN: dict[str, Any] = {"value": "unknown"}
_MAX_SENTENCES = 2000  # a real posting is far shorter; a hostile one costs linear time

# A role for new graduates, never a mention of graduates: "mentor new grads" and "college
# graduate with 7+ years" are senior jobs. Unknown beats a wrong yes.
_NEW_GRAD_TITLE = re.compile(r"\bnew[ -]grad(?:uate)?s?\b", re.IGNORECASE)
_NEW_GRAD = re.compile(
    r"\bnew[ -]grad(?:uate)?\s+(?:role|position|program|opening|hire|job)s?\b"
    r"|\bfor\s+(?:new|recent)\s+grad(?:uate)?s\b"
    r"|\b(?:new|recent)\s+grad(?:uate)?s\s+(?:are\s+|is\s+)?(?:welcome|encouraged)\b"
    r"|\bclass of 20\d\d\b|\bgraduating (?:in|by) (?:\w+ )?20\d\d\b|\bearly[- ]career program\b",
    re.IGNORECASE,
)
# 3 or more years asked anywhere ("8+ years", "3-5 years", "after 8 years"): not a new grad job.
_YEARS = re.compile(r"\b(?:[3-9]|[1-9]\d)\s*\+?\s*(?:-\s*\d+\s*)?(?:or more\s+)?years?\b", re.I)
# Capitals only: "opt in" and "opt for" are plain English, OPT and CPT are student work permits.
_OPT_CPT = re.compile(r"\b(?:OPT|CPT)\b")
# A yes needs a welcome word or a "Visa:" list; any refusal word in the sentence is a no.
_WELCOME = re.compile(
    r"\b(?:welcomed?|accepted|eligible|encouraged|ok|okay|considered|open to|can apply"
    r"|may apply)\b|^\s*visas?(?:\s+\w+)?\s*:",
    re.IGNORECASE,
)
_REFUSE = re.compile(
    r"\b(?:no|not|never|cannot|can ?not|can't|won't|unable|ineligible|only)\b", re.IGNORECASE
)
# The employer itself: "we are", "X is a"; experience at one, or a client, says nothing about it.
_NONPROFIT = re.compile(
    r"\b(?:we are|we're|is)(?:\s+not)?\s+(?:an?\s+)?(?:[\w()-]+\s+){0,2}?"
    r"(?:non-?profit|not-for-profit|501\s?\(c\)\s?\(3\)|cap[- ]exempt)",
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
        "new_grad": _new_grad(title, text),
        "opt_cpt": _opt_cpt(text),
        "nonprofit": _said(_NONPROFIT, text),
    }


def _new_grad(title: str, text: str) -> dict[str, Any]:
    said = _said(_NEW_GRAD_TITLE, title)
    if said["value"] == "unknown":
        said = _said(_NEW_GRAD, text)
    if said["value"] == "yes" and _YEARS.search(f"{title}\n{text}"):
        return UNKNOWN
    return said


def _opt_cpt(text: str) -> dict[str, Any]:
    for sentence in islice(SENTENCES.split(text), _MAX_SENTENCES):
        if m := _OPT_CPT.search(sentence):
            if _REFUSE.search(sentence):
                return _fact("no", sentence, m)
            if _WELCOME.search(sentence):
                return _fact("yes", sentence, m)
    return UNKNOWN


def _said(pattern: re.Pattern[str], text: str) -> dict[str, Any]:
    for sentence in islice(SENTENCES.split(text), _MAX_SENTENCES):
        if m := pattern.search(sentence):
            refused = (
                _NOT_BEFORE.search(sentence[: m.start()])
                or re.search(r"\bnot\b(?!-for-profit)", m[0], re.IGNORECASE)
                or _NOT_AFTER.search(sentence[m.end() :])
            )
            return _fact("no" if refused else "yes", sentence, m)
    return UNKNOWN


def _fact(value: str, sentence: str, m: re.Match[str]) -> dict[str, Any]:
    quote = clip(sentence.strip(), m.re.search(sentence.strip()))
    return {"value": value, "quote": quote, "source": "rules", "confidence": 0.9}

"""Job level (seniority) from the title only. No level word means unknown, never a guess; words in
the text ("work with senior leaders") never count.

One level per title, the first rule that matches wins: "Senior Manager" is manager, "Lead Architect"
is lead, "Principal Architect" is principal, "Associate Director" is director. "Head of ..." is
director; VP, Chief and C-level titles are executive. Numerals count only at the end of the title or
before , ( | / -: I and 1 are entry level, II and 2 mid level, III to V and 3 to 5 senior.
"""

import re
from typing import Any

from careeros_api.jobs.text import QUOTE_MAX

UNKNOWN: dict[str, Any] = {"value": "unknown"}
_END = r"(?=\s*(?:$|[,(|/\-\u2013]))"
_RULES = (
    (
        "internship",
        r"\b(?:intern|internship|co-?op|apprentice)\b"
        r"(?!\s+program\s+(?:manager|coordinator|director|lead|specialist))",
    ),
    ("executive", r"\b(?:vp|svp|evp|vice president|chief|cto|cio|ciso|cfo|ceo)\b"),
    ("director", r"\b(?:director|head of)\b"),
    ("manager", r"\bmanager\b"),
    ("lead", r"\blead\b"),
    ("principal", r"\b(?:principal|distinguished)\b"),
    # "Staff Accountant" or "Staff Nurse" is not the staff engineering level.
    (
        "staff",
        r"\bstaff\s+(?:software|backend|front[ -]?end|full[ -]?stack|platform|data|ai|ml"
        r"|machine learning|security|site reliability|sre|infrastructure|cloud|devops|product"
        r"|engineer|engineering|developer|scientist|designer)\b"
        r"|\b(?:engineer|developer|scientist)\s*[,(]\s*staff\b",
    ),
    ("architect", r"\barchitect\b"),
    # (?-i:...) keeps numerals case-sensitive: a lowercase "i" or "v" is a word, not a level.
    ("senior", r"\b(?:sr|senior)\b|\b(?-i:III|IV|V|[345])\b" + _END),
    ("mid_level", r"\b(?:mid|mid-level|intermediate)\b|\b(?-i:II|2)\b" + _END),
    ("junior", r"\b(?:jr|junior|associate)\b"),
    ("entry_level", r"\b(?:entry|graduate|new grad|early career)\b|\b(?-i:I|1)\b" + _END),
)
_COMPILED = tuple((value, re.compile(pattern, re.IGNORECASE)) for value, pattern in _RULES)
# Words that look like a level but name the work: "Lead Generation", "Data Entry", "Mid-Market",
# "Executive Assistant to the CEO", "Grade 5" (a pay grade), "Senior Care" (care for older people).
_NO_LEVEL = re.compile(
    r"\blead[ -](?:generation|gen)\b|\blead-to\b|\bdata entry\b|\bmid[ -]market\b"
    r"|\b(?:executive\s+)?assistant\s+to\b.*|\bexecutive assistant\b|\b(?:grade|band|step)\s*\d+\b"
    r"|\bsenior (?:care|living|services|citizens?)\b",
    re.IGNORECASE,
)


def level(title: str) -> dict[str, Any]:
    cleaned = _NO_LEVEL.sub(" ", title)
    for value, pattern in _COMPILED:
        if pattern.search(cleaned):
            quote = title.strip()[:QUOTE_MAX]
            return {"value": value, "quote": quote, "source": "rules", "confidence": 0.9}
    return UNKNOWN

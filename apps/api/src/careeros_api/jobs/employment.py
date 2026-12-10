"""Employment type read from the title and text, for boards without an employment field.

Only plain statements count: "Contract role", "6-month contract", "Employment type: Full-time".
Words that only look like a type do not: "full-time employees" in the benefits, "full-time hours",
"contract management", "contractors", "Internal Tools". A posting may offer several types
("Full-time or contract"), so the value is a list; nothing plain means unknown, never a guess.
"""

import re
from typing import Any

from careeros_api.jobs.text import SENTENCES, clip

UNKNOWN: dict[str, Any] = {"value": "unknown"}
_C2H = r"(?:contract|temp)[- ]to[- ](?:hire|perm(?:anent)?)|c2h"
_NOT_CONTRACT_TO = r"(?![- ]to[- ])"
# "full-time employees", "full-time hours": about people or hours, not this job. "Full-time employee
# role" is still the job.
_NOT_PEOPLE = (
    # "full-time employees" is the team; a singular "employee" is decided by _employee_is_this_job.
    r"(?!\s+(?:employees\b|hours?\b|hrs\b|schedule\b|availability\b"
    r"|equivalent\b|staff\b|students?\b|workers?\b|team\s+members?\b))"
)
_RULES = (
    ("contract_to_hire", rf"\b(?:{_C2H})\b"),
    (
        "contract",
        r"\b(?:w-?2|c2c|corp[- ]to[- ]corp|1099|(?:\d{1,2}\+?|six|twelve)[- ]?"
        r"(?:months?|mos?|years?|yrs?|weeks?)|long[- ]term|short[- ]term|temporary|hourly)"
        r"\s+contract\b" + _NOT_CONTRACT_TO,
    ),
    (
        "contract",
        r"\bcontract\s+(?:role|position|job|opportunity|assignment|engagement|basis|only|length"
        r"|duration|on\s+(?:a\s+)?w-?2|with\s+(?:an?\s+|possible\s+)?extension)\b",
    ),
    # The word on its own: "Contract, C2C accepted.", "(Contract)", "Full-time or contract (W2)".
    (
        "contract",
        r"(?:^|[:(|/\u2013\u2014]|\bor\b)\s*contract\s*(?=$|[,.;()|/\u2013\u2014]|or\b)",
    ),
    ("full_time", r"\bfull[- ]?time\b" + _NOT_PEOPLE),
    (
        "full_time",
        r"\bpermanent\s+(?:role|position|job|employee|employment|hire|placement|opportunity)\b"
        r"|\bdirect[- ]hire\b",
    ),
    ("part_time", r"\bpart[- ]?time\b" + _NOT_PEOPLE),
    (
        "temporary",
        r"\btemp(?:orary)?\s+(?:\d{1,2}[- ]?(?:months?|weeks?)\s+)?"
        r"(?:role|position|job|assignment|employment|basis|opportunity"
        r"|contract)\b",
    ),
)
_COMPILED = tuple((value, re.compile(pattern, re.IGNORECASE)) for value, pattern in _RULES)
# "Employment type: Contract / Full-time": every type word after the label counts.
_FIELD = re.compile(
    r"(?:\b(?:employment|job|position|engagement|role|work)\s+type|^\s*(?:type|employment))\s*:"
    r"(?P<value>.{0,80})",
    re.IGNORECASE,
)
_FIELD_WORDS = (
    ("contract_to_hire", rf"\b(?:{_C2H})\b"),
    ("contract", r"\bcontract(?:or)?\b" + _NOT_CONTRACT_TO),
    ("full_time", r"\bfull[- ]?time\b|\bpermanent\b(?!\s+resident)|\bdirect[- ]hire\b"),
    ("part_time", r"\bpart[- ]?time\b"),
    ("temporary", r"\btemp(?:orary)?\b" + _NOT_CONTRACT_TO),
    ("internship", r"\bintern(?:ship)?\b"),
)
_FIELD_COMPILED = tuple((v, re.compile(p, re.IGNORECASE)) for v, p in _FIELD_WORDS)
# Only in the title: "Software Engineering Intern". "Internal" and "International" are other words.
_INTERN_TITLE = re.compile(
    r"\b(?:intern|internship|co-?op)\b"
    r"(?!\s+program\s+(?:manager|coordinator|director|lead|specialist))",
    re.IGNORECASE,
)
# A refusing word just before the type: "not a contract role", "No full-time".
_REFUSED_BEFORE = re.compile(r"\b(?:no|not|non|never)\b(?:\W+\w+){0,2}\W*$|n't\W*$", re.IGNORECASE)
# Every rule needs one of these words: a sentence without them is skipped cheaply.
_MAYBE = re.compile(r"contract|full|part|temp|perman|direct|c2h|type|employment", re.IGNORECASE)
_TITLE_PARTS = re.compile(r"[\u2013\u2014|,()\[\]]|\s-\s")
# Work paid only through the person's own company (C2C) or as 1099 is never an employee job.
_CONTRACTOR_TERMS = {"c2c", "1099"}
_PAY_TERMS = {"c2c", "1099", "w2", "w2_only"}


def employment_type(title: str, text: str, tax_terms: Any) -> dict[str, Any]:
    """tax_terms: the job's tax terms fact value (a list, or "unknown")."""
    found: set[str] = set()
    quote = None
    if m := _INTERN_TITLE.search(title):
        found.add("internship")
        quote = clip(title.strip(), m)
    # Each title part on its own line, so "(Contract)" reads like a line saying only "Contract".
    lines = [part.strip() for part in _TITLE_PARTS.split(title)]
    for sentence in SENTENCES.split("\n".join([*lines, text])):
        said = _types_in(sentence)
        if said:
            found |= said[0]
            quote = quote or clip(sentence.strip(), said[1])
    terms = set(tax_terms) & _PAY_TERMS if isinstance(tax_terms, list) else set()
    if terms and terms <= _CONTRACTOR_TERMS:
        found.discard("full_time")  # "Full-time, C2C only": unclear, so not stated
    if not found or quote is None:
        return UNKNOWN
    return {"value": sorted(found), "quote": quote, "source": "rules", "confidence": 0.9}


def _types_in(sentence: str) -> tuple[set[str], re.Match[str]] | None:
    if not _MAYBE.search(sentence):
        return None
    found: set[str] = set()
    first: re.Match[str] | None = None
    if field := _FIELD.search(sentence):
        value = field["value"]
        for kind, pattern in _FIELD_COMPILED:
            if (said := pattern.search(value)) and (
                kind != "full_time" or _employee_is_this_job(value, said)
            ):
                found.add(kind)
                first = first or field
    for kind, pattern in _COMPILED:
        for m in pattern.finditer(sentence):
            if kind == "full_time" and not _employee_is_this_job(sentence, m):
                continue
            if not _REFUSED_BEFORE.search(sentence, max(0, m.start() - 40), m.start()):
                found.add(kind)
                first = first or m
                break
    return (found, first) if first else None


# "Full-time employee" is this job's type when it opens a sentence ("Full-time employee, salary …"),
# follows a label ("Position: Full-time employee") or follows "hiring a", "as a", "is a". It is not
# when "employee" only describes the next word ("referral bonus", "benefit"), in a question or a
# "no", or after a negation ("will not be hired as a full-time employee"). A wrong type is worse
# than none, so anything else counts as about the staff.
_EMPLOYEE_AFTER = re.compile(
    r"\s+employee\b(?P<no>\s*[:(\-\u2013\u2014]\s*(?:no|none|n/?a|not\s+applicable)\b)?(?:\s+(?P<next>[a-z]+))?",
    re.IGNORECASE,
)
_MODIFIED = {
    "referral",
    "benefit",
    "benefits",
    "handbook",
    "program",
    "discount",
    "perk",
    "perks",
    "plan",
    "policy",
    "bonus",
}
_THIS_JOB_BEFORE = re.compile(
    r"(?:\b(?:position|job\s+type|type|employment)\s*:|\b(?:hiring|as|is)\s+an?)\s*$",
    re.IGNORECASE,
)
_NEGATED_BEFORE = re.compile(r"\b(?:not|never|no\s+longer|won't|will\s+not|cannot|can't)\b", re.I)
_NO_AFTER = re.compile(r"\?|\bno\b", re.IGNORECASE)
# The "no" or "?" must be in the same clause: "hiring a full-time employee; no relocation".
_CLAUSE_END = re.compile(r"[;,.]")


def _employee_is_this_job(sentence: str, m: re.Match[str]) -> bool:
    after = _EMPLOYEE_AFTER.match(sentence, m.end())
    if after is None:
        return True
    rest, before = sentence[after.end() :], sentence[: m.start()]
    if end := _CLAUSE_END.search(rest):
        rest = rest[: end.start()]
    if after["no"] or (after["next"] or "").lower() in _MODIFIED:
        return False
    if _NO_AFTER.search(rest) or _NEGATED_BEFORE.search(before):
        return False
    return not before.strip() or bool(_THIS_JOB_BEFORE.search(before))

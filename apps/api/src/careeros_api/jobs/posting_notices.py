"""What the posting says about the opening itself (CO-FND-10, Ontario 2026 job-posting rules): a
real vacancy or a pipeline, when they expect to hire, whether AI screens applications, and where
the job is. Each answer quotes the posting; when nothing is said the answer is unknown."""

import re
from datetime import date, datetime
from typing import Any

from careeros_api.jobs.quality import evergreen_pattern
from careeros_api.jobs.text import clip, sentence_with

UNKNOWN: dict[str, Any] = {"value": "unknown"}

_CURRENT = re.compile(r"\b(?:existing|current)\s+(?:vacancy|opening|position)\b", re.IGNORECASE)
_NOT = re.compile(r"\b(?:no|not)\b", re.IGNORECASE)
_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = (
    rf"(?P<date>\d{{4}}-\d{{2}}-\d{{2}}|{_MONTHS}\s+\d{{1,2}},?\s+\d{{4}}"
    rf"|\d{{1,2}}\s+{_MONTHS}\s+\d{{4}})"
)
_HIRE_BY = re.compile(
    r"\b(?:applications?\s+(?:close|closes|are\s+due|deadline)|closing\s+date|apply\s+by"
    r"|deadline\s+to\s+apply|(?:expect|plan)\s+to\s+(?:fill|hire)\b[^.]{0,40}?\bby)"
    rf"\b[^.\d]{{0,20}}?{_DATE}",
    re.IGNORECASE,
)
_AI = re.compile(
    r"\b(?:ai|artificial\s+intelligence|automated\s+(?:tools?|systems?|decision))\b[^.]{0,60}?"
    r"\b(?:screen|assess|evaluate|rank|select|review)\w*\b[^.]{0,30}?"
    r"\b(?:applications?|applicants?|candidates?|resumes?)\b",
    re.IGNORECASE,
)
# The employer says it uses AI on this hiring ("We use AI…", "AI tools may be used…"); AI named as
# the work ("You will build AI models that rank candidates") or a skill ("experience with") is not.
_USED = re.compile(r"\b(?:we|our)\b[^.]{0,40}?\buse[sd]?\b|\b(?:is|are|be|being)\s+used\b", re.I)
_DUTY = re.compile(
    r"\byou\s+will\b|\bexperience\b|\bskills?\b|\ba\s+plus\b|\bclients?\b|\bcustomers?\b",
    re.IGNORECASE,
)
# A place in Ontario as a board writes it: "Toronto, Ontario" or "Ottawa, ON".
_ONTARIO = re.compile(r",\s*(?:ontario|on)\b(?:\s*,\s*canada)?\s*$", re.IGNORECASE)


def posting_notices(text: str, locations: tuple[str, ...]) -> dict[str, Any]:
    return {
        "vacancy_status": _vacancy(text),
        "expected_hire_by": _hire_by(text),
        "ai_used_disclosed": _ai_used(text),
        "jurisdiction": _jurisdiction(locations),
    }


def _fact(value: str, quote: str) -> dict[str, Any]:
    return {"value": value, "quote": quote, "source": "rules", "confidence": 0.9}


def _vacancy(text: str) -> dict[str, Any]:
    said = sentence_with(_CURRENT, text)
    if said and not _NOT.search(said):  # "There is no current vacancy" is not one
        return _fact("current", said)
    said = sentence_with(evergreen_pattern(), text)
    return _fact("pipeline_only", said) if said else UNKNOWN


def _hire_by(text: str) -> dict[str, Any]:
    said = sentence_with(_HIRE_BY, text)
    m = _HIRE_BY.search(said or "")
    if said is None or m is None:
        return UNKNOWN
    day = _day(m["date"])
    return _fact(day.isoformat(), said) if day else UNKNOWN


def _day(said: str) -> date | None:
    # "3 March 2027" -> "3 Mar 2027", so one format reads both month spellings.
    cleaned = re.sub(r"\b([A-Za-z]{3})[A-Za-z]*\b", r"\1", re.sub(r"[.,]", "", said))
    for fmt in ("%Y-%m-%d", "%b %d %Y", "%d %b %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None  # "February 30" is no day


def _ai_used(text: str) -> dict[str, Any]:
    said = sentence_with(_AI, text)
    if said is None or _NOT.search(said) or _DUTY.search(said) or not _USED.search(said):
        return UNKNOWN
    return _fact("disclosed", clip(said, _AI.search(said)))


def _jurisdiction(locations: tuple[str, ...]) -> dict[str, Any]:
    # shortcut: Ontario only (the rules the book names); add other places when their rules apply.
    if len(locations) == 1 and _ONTARIO.search(locations[0]):
        return _fact("Ontario, Canada", locations[0])
    return UNKNOWN

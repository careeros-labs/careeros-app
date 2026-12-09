"""Friction: steps that cost the applicant a lot of time or their own money. Each is a "check"
warning with the posting's words, never a scam sign and never a reason to hide the job.

Ported from careeros jobs/briefing.py (friction) and rules/effort.json: a take-home task of
LONG_TASK_HOURS or more that is not said to be paid. New here: costs you pay yourself, many
assessments, and a long application form.
"""

import re
from collections.abc import Callable

LONG_TASK_HOURS = 3
LONG_FORM_MINUTES = 30
MANY_ASSESSMENTS = 3  # sentences that name an assessment

_TASK = re.compile(
    r"\b(?:take[- ]home|assignment|case study|coding challenge|work sample|trial project"
    r"|(?:coding |technical )?exercise)\b",
    re.I,
)
_PAID = re.compile(r"\b(?:paid|we pay|compensated|stipend|honorarium)\b", re.I)
_NO = re.compile(r"\bno\s+$", re.I)
_NO_REACH = 20  # "no" is looked for only this far back, so long text stays linear
# "4-6 hours", "about 8 hrs"; a range counts by its top. Not "8 hours a day": that is the job.
_HOURS = re.compile(
    r"(\d{1,2})(?:\s*(?:-|\u2013|to)\s*(\d{1,2}))?\s*(?:hours?|hrs?)\b(?!\s*(?:a|per)\s+(?:day|week))",
    re.I,
)
_COSTS = re.compile(
    r"\bat (?:your|their|the (?:candidate|applicant)'?s?) own (?:expense|cost)\b"
    r"|\b(?:you|candidates?|applicants?|employees?|contractors?)\s+"
    r"(?:will |must |are required to |need to |are responsible for )?"
    r"(?:pay|paying|cover|bear)(?: for| the cost of)?\s+(?:your |their |the |a |any )?(?:own )?"
    r"(?:background|drug|training|certification|equipment|uniform|licens|travel)"
    r"|\bdeducted from (?:your|the) (?:first )?(?:pay|paycheck|salary|wages?)\b",
    re.I,
)
_ASSESSMENT = re.compile(
    r"\b(?:assessments?|hackerrank|codility|codesignal"
    r"|(?:online|coding|technical|skills?|personality|cognitive(?: ability)?|aptitude"
    r"|psychometric|written) tests?)\b",
    re.I,
)
_SEVERAL = re.compile(
    r"\b(?:multiple|several|a series of|three|four|3|4) (?:online |coding |technical )?"
    r"(?:assessments|tests)\b",
    re.I,
)
_UNIT = r"(\d{1,3})\s*(minutes|mins|hours?|hrs?)\b"
_LONG_FORM = re.compile(
    r"\b(?:application|questionnaire|form)\b[^.]{0,40}?\b(?:takes?|requires?)\b[^.\d]{0,25}"
    + _UNIT
    + r"|\b(?:allow|set aside|plan for)\s+(?:about |around |approximately |up to )?"
    + _UNIT
    + r"[^.]{0,40}\b(?:application|questionnaire|form)\b",
    re.I,
)

Found = tuple[str, str, str, int, int]  # code, reason, sentence, match start, match end
Rule = Callable[[str], re.Match[str] | None]


def friction(sentences: list[str]) -> list[Found]:
    """One finding per kind, each from the first sentence that shows it."""
    found = [
        _first(sentences, "long_unpaid_task", _long_task),
        _first(sentences, "you_pay_costs", lambda s: _COSTS.search(s)),
        _many_assessments(sentences),
        _first(sentences, "long_application", _long_form),
    ]
    return [f for f in found if f is not None]


REASONS = {
    "long_unpaid_task": "Asks for a take-home task of 3 hours or more and does not say it is paid.",
    "you_pay_costs": "Says you pay some costs yourself, such as a background check or training.",
    "many_assessments": "Asks for several tests or assessments before an interview.",
    "long_application": "Says the application itself takes 30 minutes or more.",
}


def _first(sentences: list[str], code: str, rule: Rule) -> Found | None:
    for s in sentences:
        if m := rule(s):
            return code, REASONS[code], s, m.start(), m.end()
    return None


def _long_task(s: str) -> re.Match[str] | None:
    task = _first_task_not_refused(s)
    if task is None or _PAID.search(s):
        return None
    hours = [int(m[2] or m[1]) for m in _HOURS.finditer(s)]
    return task if hours and max(hours) >= LONG_TASK_HOURS else None


def _first_task_not_refused(s: str) -> re.Match[str] | None:
    """The first task word not after "no". A task word right after a refused one is refused too:
    "No take-home exercise" names one task, not two."""
    refused, end = False, -1
    for m in _TASK.finditer(s):
        joined = refused and not s[end : m.start()].strip(" -")
        refused = joined or _NO.search(s[max(0, m.start() - _NO_REACH) : m.start()]) is not None
        end = m.end()
        if not refused:
            return m
    return None


def _many_assessments(sentences: list[str]) -> Found | None:
    if several := _first(sentences, "many_assessments", lambda s: _SEVERAL.search(s)):
        return several
    named = [s for s in sentences if _ASSESSMENT.search(s)]
    if len(named) < MANY_ASSESSMENTS:
        return None
    return _first(named[:1], "many_assessments", lambda s: _ASSESSMENT.search(s))


def _long_form(s: str) -> re.Match[str] | None:
    for m in _LONG_FORM.finditer(s):
        amount, unit = (m[1], m[2]) if m[1] else (m[3], m[4])
        minutes = int(amount) * (1 if unit.lower().startswith("m") else 60)
        if minutes >= LONG_FORM_MINUTES:
            return m
    return None

"""The legal mapper (CO-ANS-02, CO-LEGAL-01): the person's saved US work status, turned into facts,
and a form's real options give the one true option, or None so the person answers.

Code only, never AI. Options are read whole-word on cleaned text ("Non-citizen" is never "No"), and
there is no fallback to a first option. A citizenship claim comes only from the status "citizen":
a false claim to be a US citizen for private employment makes a person inadmissible
(INA 212(a)(6)(C)(ii)). Legal tick boxes are never answered (CO-ANS-04). Question and option text
come from a web page: they are only matched against these patterns, never followed.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from careeros_api.profile import answers
from careeros_api.profile.schemas import FormQuestion


@dataclass(frozen=True)
class Facts:
    """None = the status alone does not tell; the person answers."""

    citizen: bool
    resident: bool  # lawful permanent resident (green card)
    any_employer: bool | None  # may work for any US employer with no sponsorship
    now: bool | None  # needs sponsorship to start a new job now
    future: bool | None  # will need sponsorship later


# General information from the status alone; the person can always answer a form by hand.
FACTS: dict[str, Facts] = {
    "citizen": Facts(citizen=True, resident=False, any_employer=True, now=False, future=False),
    "green_card": Facts(citizen=False, resident=True, any_employer=True, now=False, future=False),
    # Authorized for the current H-1B employer only: a new employer must file (a transfer).
    "h1b": Facts(citizen=False, resident=False, any_employer=False, now=True, future=True),
    # The EAD covers now; staying on after OPT needs an employer's petition.
    "opt": Facts(citizen=False, resident=False, any_employer=None, now=False, future=True),
    "stem_opt": Facts(citizen=False, resident=False, any_employer=None, now=False, future=True),
    "h4_ead": Facts(citizen=False, resident=False, any_employer=None, now=False, future=None),
}
# A typed answer to "What is your citizenship status?".
STATUS_TEXT = {
    "citizen": "US citizen",
    "green_card": "Lawful permanent resident; authorized to work for any US employer",
    "h1b": "H-1B visa holder",
    "opt": "F-1 student on OPT",
    "stem_opt": "F-1 student on STEM OPT",
    "h4_ead": "H-4 EAD holder",
}

_STATUS_QUESTION = re.compile(
    r"\bcitizen\w*\b|\bresiden\w*\b|\b(immigration|visa|legal|work authori[sz]ation) status\b"
)
_NON_CITIZEN = re.compile(r"\bnon citizen\b|\bnot a (u s |us |united states )?citizen\b")
_RESIDENT = re.compile(r"\bpermanent resident\b|\bgreen card\b|\blawful permanent\b|\blpr\b")
_ANY_EMPLOYER = re.compile(r"\bany (us |u s )?employer\b")
_NOW = re.compile(r"\b(now|currently|immediately)\b")
_LATER = re.compile(r"\b(future|later|eventually)\b")
_NO_NEED = re.compile(
    r"\bno restriction\b|\b(do not|don t|will not|won t|not) (and will not )?(require|need)\b"
)
_NEED = re.compile(r"\b(require|need|yes)\b")
# Most specific first: an option naming the person's own status beats a general true one.
_STATUS_RANK = {"citizen": 0, "resident": 0, "citizen_or_resident": 1, "non_citizen_any": 2}


def answer(question: FormQuestion, status: str | None) -> str | None:
    """The true option (or typed text) for a work-status question, or None."""
    facts = FACTS.get(status or "")
    if facts is None or question.field_type == "checkbox":
        return None
    text = answers.clean(question.text)
    if answers.ELSEWHERE.search(text):
        return None
    key = answers.classify(question.text)
    if key in YES_NO and (said := _yes_no(question, YES_NO[key](facts))) is not None:
        return said
    if not question.options:
        if _STATUS_QUESTION.search(text) and status in STATUS_TEXT and key is None:
            return STATUS_TEXT[status]
        return None
    if "sponsor" in text or answers.AUTH.search(text):
        found = _one(question.options, lambda option: _sponsorship(option, facts))
        if found is not None:
            return found
    if _STATUS_QUESTION.search(text):
        return _status_option(question.options, facts)
    return None


def _any(facts: Facts) -> bool | None:
    if facts.now or facts.future:
        return True
    return False if facts.now is False and facts.future is False else None


YES_NO: dict[str, Callable[[Facts], bool | None]] = {
    "us_citizen": lambda f: f.citizen,
    "authorized_to_work": lambda _: True,  # every saved status works in the US today
    "sponsorship": _any,
    "sponsorship_now": lambda f: f.now,
    "sponsorship_future": lambda f: f.future,
}


def _yes_no(question: FormQuestion, value: bool | None) -> str | None:
    if value is None:
        return None
    return answers.pick(value, question.options) if question.options else answers.as_text(value)


def _sponsorship(option: str, facts: Facts) -> bool | None:
    """Whether a three-way sponsorship option is true: never, later only, or now."""
    words = answers.clean(option)
    if _NO_NEED.search(words):
        kind = "never"
    elif _LATER.search(words) and not _NOW.search(words):
        kind = "later"
    elif _NOW.search(words) and _NEED.search(words):
        kind = "now"
    else:
        return None
    if facts.now is None or (kind != "now" and facts.future is None):
        return None
    if kind == "now":
        return facts.now
    return not facts.now and facts.future == (kind == "later")


def _status_option(options: list[str], facts: Facts) -> str | None:
    true: list[tuple[int, str]] = []
    for option in options:
        kind = _status_kind(answers.clean(option))
        if kind is not None and _status_true(kind, facts):
            true.append((_STATUS_RANK[kind], option))
    if not true:
        return None
    best = min(rank for rank, _ in true)
    found = [option for rank, option in true if rank == best]
    return found[0] if len(found) == 1 else None


def _status_kind(words: str) -> str | None:
    if _NON_CITIZEN.search(words):
        return "non_citizen_any" if _ANY_EMPLOYER.search(words) else None
    citizen = re.search(r"\bcitizen\b", words) is not None
    resident = _RESIDENT.search(words) is not None
    if citizen and resident:
        return "citizen_or_resident"
    if citizen:
        return "citizen"
    return "resident" if resident else None


def _status_true(kind: str, facts: Facts) -> bool:
    if kind == "citizen":
        return facts.citizen
    if kind == "resident":
        return facts.resident
    if kind == "citizen_or_resident":
        return facts.citizen or facts.resident
    return not facts.citizen and facts.any_employer is True


def _one(options: list[str], true: Callable[[str], bool | None]) -> str | None:
    """The only option that is true, or None (none or several)."""
    found = [option for option in options if true(option)]
    return found[0] if len(found) == 1 else None

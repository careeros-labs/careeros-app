"""F10 / CO-PROF-09: the submittal (bench) card a vendor needs to submit a contract seeker.

Built only from the person's own records, by rules (no AI): contact details, preferences (work
status only when stored with their OK), saved answers, proven skills and case studies. A line
with a private number (platform/sensitive) or that names a birth date, passport, visa number or ID
is left out, so nothing a scam asks for "before the offer" reaches the card. Nothing is sent: the
person prints, copies or saves it.
"""

import re
from typing import Any

from careeros_api.bench.schemas import BenchCardOut, CardLink
from careeros_api.evidence.schemas import CaseStudyOut, SkillProof
from careeros_api.platform.sensitive import find
from careeros_api.profile.schemas import EngagementConfirmedOut

STATUS = {
    "citizen": "US citizen",
    "green_card": "Green card holder (US permanent resident)",
    "h1b": "H-1B",
    "opt": "F-1 OPT",
    "stem_opt": "F-1 STEM OPT",
    "h4_ead": "H-4 EAD",
}  # "other" has no words of its own, so the card leaves it out
WORKPLACE = {
    "onsite_or_remote": "On site or remote",
    "onsite_preferred": "On site preferred",
    "remote_preferred": "Remote preferred",
    "remote_only": "Remote only",
}
TAX = {"w2": "W2", "c2c": "C2C", "1099": "1099"}
LINKS = (("linkedin_url", "LinkedIn"), ("github_url", "GitHub"), ("website_url", "Website"))
MAX_SKILLS = 8
MAX_HIGHLIGHTS = 3
_FIRST_SENTENCE = re.compile(r"(?<=[.!?])\s")
# What only an employer may ask for, and only after an offer (I-9 time), never a vendor.
_PRIVATE = re.compile(
    r"\b(born|birth|d\.?o\.?b|passport|visa\s+(no|num|number)|i-94|a-number|alien\s+(no|number)"
    r"|green\s+card\s+(no|num|number|#)|ead|receipt\s+(no|num|number|#)"
    r"|driver'?s?\s+licen[cs]e|ssn|social\s+security)(?!\w)",
    re.IGNORECASE,
)


def _clean(text: Any) -> str | None:
    """The text, or None when it is empty or holds a private number."""
    if not isinstance(text, str) or not text.strip():
        return None
    if find(text) is not None or _PRIVATE.search(text):
        return None
    return " ".join(text.split())


def _highlight(study: CaseStudyOut) -> str | None:
    line = study.result or study.built
    first = _FIRST_SENTENCE.split(line.strip(), maxsplit=1)[0] if line else None
    return _clean(f"{study.title}: {first}") if first else None


def build(
    prefs: dict[str, Any],
    contact: dict[str, Any],
    answers: dict[str, Any],
    proof: list[SkillProof],
    studies: list[CaseStudyOut],
    current: EngagementConfirmedOut | None = None,
) -> BenchCardOut:
    first, last = _clean(contact.get("first_name")), _clean(contact.get("last_name"))
    name = " ".join(p for p in (first, last) if p) or None
    titles = prefs.get("titles") or []
    title = _clean(contact.get("current_title")) or _clean(titles[0] if titles else None)
    status = (
        STATUS.get(prefs.get("work_status") or "")
        if prefs.get("work_status_consent") is True
        else None
    )
    floors = prefs.get("rate_floors") or []
    has_rate = any(f.get("tax_term") in ("w2", "c2c") for f in floors)
    years = contact.get("years_experience")
    place = ", ".join(p for p in (_clean(contact.get(k)) for k in ("city", "state")) if p) or None
    relocate = answers.get("relocate")
    skills = sorted(
        (p for p in proof if p.level != "none" and _clean(p.skill)),
        key=lambda p: p.level != "proven",
    )[:MAX_SKILLS]
    highlights = [
        line
        for study in studies
        if study.sources_missing == 0 and (line := _highlight(study)) is not None
    ][:MAX_HIGHLIGHTS]
    links = [
        CardLink(label=label, url=url)
        for key, label in LINKS
        if (url := _clean(contact.get(key))) is not None
    ]
    available = _clean(answers.get("start_date"))
    missing = [
        what
        for what, empty in (
            ("your name", name is None),
            ("your work status (Profile, with your OK)", status is None),
            ("your W2 or C2C rate (Profile)", not has_rate),
            ("your start date (answer bank)", available is None),
            (
                "a confirmed story for a skill (Evidence)",
                not any(s.level == "proven" for s in skills),
            ),
        )
        if empty
    ]
    return BenchCardOut(
        name=name,
        title=title,
        work_status=status,
        years_experience=years if isinstance(years, int) else None,
        available_from=available,
        notice=_clean(answers.get("notice_period")),
        location=place,
        workplace=WORKPLACE.get(prefs.get("workplace") or ""),
        relocate=relocate if isinstance(relocate, bool) else None,
        skills=skills,
        highlights=highlights,
        links=links,
        missing=missing,
        current_client=_clean(current.client) if current else None,
        employer_of_record=_clean(current.employer_of_record) if current else None,
        tax_type=TAX.get(current.tax_type or "") if current else None,
    )

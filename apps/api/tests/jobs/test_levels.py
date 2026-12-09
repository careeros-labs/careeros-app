"""Job level from the title only; no level word means unknown, never a guess."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.levels import level
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.service import job_card

TITLES = [
    ("Software Engineering Intern", "internship"),
    ("Summer Internship - Data", "internship"),
    ("Co-op Student, Backend", "internship"),
    ("Apprentice Developer", "internship"),
    ("Apprentice Electrician", "internship"),
    ("Internal Tools Engineer", None),
    ("Intern Program Manager", "manager"),
    ("Internal Audit Manager", "manager"),
    ("Director of Internships", "director"),
    ("Director of Interns", "director"),
    ("Jr. Python Developer", "junior"),
    ("Junior Data Analyst", "junior"),
    ("Associate Software Engineer", "junior"),
    ("International Sales Associate", "junior"),
    ("Junior Partner", "junior"),
    ("Entry Level QA Tester", "entry_level"),
    ("Graduate Software Engineer", "entry_level"),
    ("New Grad Engineer", "entry_level"),
    ("New Graduate RN", "entry_level"),
    ("Early Career Data Analyst", "entry_level"),
    ("Software Engineer I", "entry_level"),
    ("Software Engineer I (Python)", "entry_level"),
    ("Developer 1", "entry_level"),
    ("Data Scientist I", "entry_level"),
    ("Postgraduate Research Fellow", None),
    ("Software Engineer II", "mid_level"),
    ("Software Engineer II, Payments", "mid_level"),
    ("Engineer 2 (Backend)", "mid_level"),
    ("Paralegal I/II", "mid_level"),
    ("Mid-Level Backend Developer", "mid_level"),
    ("Sr. Software Engineer", "senior"),
    ("SR. Software Engineer", "senior"),
    ("Sr Python Developer - C2C - Remote", "senior"),
    ("Senior Data Engineer", "senior"),
    ("Software Engineer III", "senior"),
    ("Software Engineer - Level 3", "senior"),
    ("C++ Developer 3", "senior"),
    ("Engineer V", "senior"),
    ("Senior Associate, Analytics", "senior"),
    ("Staff Engineer", "staff"),
    ("Staff Software Engineer", "staff"),
    ("Staff Data Scientist", "staff"),
    ("Software Engineer, Staff - Python", "staff"),
    ("Staff Accountant", None),
    ("Staff Nurse", None),
    ("Staff Product Manager", "manager"),
    ("Principal Engineer", "principal"),
    ("Distinguished Engineer", "principal"),
    ("Principal Architect", "principal"),
    ("Principal Consultant", "principal"),
    ("Solutions Architect", "architect"),
    ("Senior Solutions Architect", "architect"),
    ("Lead Software Engineer", "lead"),
    ("Lead Architect", "lead"),
    ("Tech Lead, Platform", "lead"),
    ("Team Lead - Support", "lead"),
    ("Engineering Manager", "manager"),
    ("Senior Manager, Data", "manager"),
    ("Tech Lead Manager", "manager"),
    ("Product Manager, Team of 5", "manager"),
    ("Director of Engineering", "director"),
    ("Senior Director, Data", "director"),
    ("Associate Director", "director"),
    ("Head of Data", "director"),
    ("VP, Engineering", "executive"),
    ("Svp, Data", "executive"),
    ("Senior Vice President", "executive"),
    ("Chief Technology Officer", "executive"),
    ("Chief of Staff", "executive"),
    ("CTO", "executive"),
    # Words that look like a level but name the work.
    ("Lead Generation Specialist", None),
    ("Lead-to-Cash Analyst", None),
    ("Software Engineer, Leads Team", None),
    ("Leadership Development Analyst", None),
    ("Leading Python Developer", None),
    ("Data Entry Clerk", None),
    ("Mid-Market Account Executive", None),
    ("Account Executive", None),
    ("Executive Assistant to the CEO", None),
    ("Analyst, Grade 5", None),
    ("Software Engineer - Senior Care Platform", None),
    ("Head Chef", None),
    ("Python Developer", None),
    ("software engineer i", None),  # a lowercase "i" is a word, not a numeral
    ("", None),
]


@pytest.mark.parametrize(("title", "expected"), TITLES)
def test_co_ing_10_level_from_the_title(title: str, expected: str | None) -> None:
    value = level(title)["value"]
    assert (None if value == "unknown" else value) == expected


def test_co_ing_10_level_quotes_the_title_and_reaches_the_job_card() -> None:
    facts = to_facts(
        RawJob(
            source_job_id="1",
            title="Senior Python Developer",
            url="https://e.x",
            text="Work with senior leaders.",
        )
    )
    assert facts["level"] == {
        "value": "senior",
        "quote": "Senior Python Developer",
        "source": "rules",
        "confidence": 0.9,
    }
    now = datetime.now(UTC)
    row = {
        "id": uuid7(),
        "title": "Senior Python Developer",
        "company_id": None,
        "facts": facts,
        "posted_at": None,
        "first_seen_at": now,
        "status": "active",
        "apply_url": None,
        "requisition_id": None,
    }
    card = job_card(row, None, None)
    assert (card.level.value, card.level.quote) == ("senior", "Senior Python Developer")
    # Stored before this rule, or a value this version does not know: null, never an error.
    assert job_card(row | {"facts": {}}, None, None).level.value is None
    unknown = facts | {"level": {"value": "wizard", "quote": "x"}}
    assert job_card(row | {"facts": unknown}, None, None).level.value is None


# Gold set: 145 fictional postings with hand labels from the old app ("either" = unclear).
POSTINGS: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "job_texts.json").read_text()
)["postings"]


def test_co_ing_10_gold_set_level_precision() -> None:
    said = right = on_unknown = 0
    errors = []
    for p in POSTINGS:
        want = str(p["labels"]["level"]).lower().replace(" ", "_").replace("-", "_")
        got = level(str(p["title"]))["value"]
        if got == "unknown" or want == "either":
            continue
        said += 1
        right += got == want
        on_unknown += want == "unknown"
        if got != want:
            errors.append((p["id"], want, got))
    # Measured when written: 31 levels said, 31 right (all 31 labelled), none on an Unknown label.
    assert right / said >= 0.95, errors
    assert on_unknown / len(POSTINGS) <= 0.02, errors


HOSTILE = [
    "Senior " * 30_000,
    "3 " * 100_000,
    "3" + " " * 200_000 + "x",
    "Executive Assistant to " * 9_000,
    "staff " * 35_000,
    "Lead-to " * 25_000,
    "a" * 200_000,
]


@pytest.mark.parametrize("title", HOSTILE, ids=lambda t: repr(t[:16]))
def test_co_ing_11_hostile_title_is_read_quickly(title: str) -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    level(title)
    assert time.process_time() - started < 0.5

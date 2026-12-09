"""Friction: hard or costly steps a posting asks for, as "check" warnings with the exact words.
Never a scam sign and never a reason to hide the job. Fictional texts only.

Ported from careeros jobs/briefing.py (friction) and rules/effort.json: a take-home task of 3
hours or more that is not said to be paid.
"""

import time

import pytest

from careeros_api.jobs.quality import quality_flags


def friction(text: str) -> dict[str, str]:
    """code -> quote of the check-level flags."""
    flags = quality_flags(text)
    for flag in flags:
        assert flag["quote"] in text
        assert len(flag["quote"]) <= 120
    return {f["code"]: f["quote"] for f in flags if f["level"] == "check"}


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (
            "Next, a take-home assignment that takes 4-6 hours to finish.",
            "Next, a take-home assignment that takes 4-6 hours to finish.",
        ),
        (
            "Shortlisted people complete a case study (about 8 hrs) before the panel.",
            "Shortlisted people complete a case study (about 8 hrs) before the panel.",
        ),
    ],
)
def test_long_take_home_task_not_said_to_be_paid_is_a_check(text: str, quote: str) -> None:
    assert friction(text) == {"long_unpaid_task": quote}


@pytest.mark.parametrize(
    "text",
    [
        "A take-home assignment of about 4 hours; we pay $200 for your time.",
        "A short coding exercise (1 hour).",
        "We work 8 hours a day and you will own the case study library.",
        "No take-home assignment.",
    ],
)
def test_short_paid_or_absent_tasks_are_calm(text: str) -> None:
    assert "long_unpaid_task" not in friction(text)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (
            "Candidates must pay for their own background check and drug test.",
            "Candidates must pay for their own background check and drug test.",
        ),
        (
            "Certification training is at your own expense.",
            "Certification training is at your own expense.",
        ),
        (
            "The cost of the uniform is deducted from your first paycheck.",
            "The cost of the uniform is deducted from your first paycheck.",
        ),
    ],
)
def test_costs_you_pay_yourself_are_a_check(text: str, quote: str) -> None:
    assert friction(text).get("you_pay_costs") == quote


def test_employer_paid_checks_stay_calm() -> None:
    assert "you_pay_costs" not in friction("We pay for your background check and training.")


def test_many_assessments_are_a_check_quoting_the_first() -> None:
    text = (
        "Step 1: an online assessment on HackerRank. Step 2: a personality test. "
        "Step 3: a cognitive ability test. Then interviews."
    )
    assert friction(text) == {"many_assessments": "Step 1: an online assessment on HackerRank."}
    assert friction("You will take one coding assessment.") == {}
    assert friction("The hiring process includes multiple assessments.") == {
        "many_assessments": "The hiring process includes multiple assessments."
    }


@pytest.mark.parametrize(
    "text",
    [
        "The application takes about 45 minutes to complete.",
        "Please allow 1 hour to complete the application form.",
        "Our application questionnaire takes approximately 60 mins.",
    ],
)
def test_a_long_application_is_a_check(text: str) -> None:
    assert friction(text) == {"long_application": text}


def test_a_short_application_is_calm() -> None:
    assert friction("The application takes about 10 minutes.") == {}


# One hostile 400,000-character text per new pattern (MAX_TEXT): each repeats what that pattern
# looks for, with no full stop, so the whole text is one sentence.
HOSTILE = [
    "no exercise " * 33_000,  # the task words after "no"
    "take-home " * 40_000,
    "paid " * 80_000,
    "4-6 hours " * 40_000,
    "you will pay for your own " * 15_000,
    "deducted from your " * 21_000,
    "assessment " * 36_000,
    "online coding tests " * 20_000,
    "multiple tests " * 26_000,
    "application takes " * 22_000,
    "set aside 45 minutes " * 19_000,
    "application " * 33_000 + "takes 90 minutes",
    "Requirements: Python SQL Server Spark is a plus " * 8_000,
    "Nice to have:\n" * 28_000,
    "a" * 400_000,
]


@pytest.mark.parametrize("text", HOSTILE, ids=lambda t: repr(t[:16]))
def test_long_hostile_text_is_read_in_well_under_half_a_second(text: str) -> None:
    from careeros_api.jobs.text import MAX_TEXT
    from careeros_api.matching.coverage import job_skills

    text = (text * 2)[:MAX_TEXT]
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    quality_flags(text)
    flags_cpu = time.process_time() - started
    started = time.process_time()
    job_skills(text, ["Fivetran", "R"])
    skills_cpu = time.process_time() - started
    assert flags_cpu < 0.5, flags_cpu
    assert skills_cpu < 0.5, skills_cpu


def test_a_task_named_twice_after_one_no_is_still_no_task() -> None:
    assert "long_unpaid_task" not in friction("No take-home exercise; a 4 hour onsite.")

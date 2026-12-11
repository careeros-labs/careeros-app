"""Employment type read from the title and text when the board has no field: only plain
statements, several types when the posting offers several, unknown when unclear."""

import json
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.employment import employment_type
from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from tests.support.timing import best_cpu_seconds


def job(title: str, text: str, employment: str | None = None) -> RawJob:
    return RawJob(
        source_job_id="1", title=title, url="https://e.x", text=text, employment=employment
    )


STAFF_BENEFITS = "Benefits for full-time employee, including 401k, are not offered."


def read(title: str, text: str) -> list[str] | None:
    value = to_facts(job(title, text))["employment_type"]["value"]
    return None if value == "unknown" else value


@pytest.mark.parametrize(
    ("title", "text", "expected"),
    [
        ("Data Engineer", "This is a 6-month contract role.", ["contract"]),
        ("Python Developer", "This is a full-time, fully remote position.", ["full_time"]),
        ("Python Developer", "Full-time. Salary $95,000.", ["full_time"]),
        ("Python Developer", "Employment type: Full-time", ["full_time"]),
        ("Python Developer", "Type: Contract / Full-time", ["contract", "full_time"]),
        (
            "Python Developer",
            "Full-time or contract (W2/C2C), your choice.",
            ["contract", "full_time"],
        ),
        ("Python Developer", "W2 contract with benefits.", ["contract"]),
        ("Python Developer", "12 month contract, possible extension.", ["contract"]),
        ("Python Developer", "Type: Long term contract - C2C OK", ["contract"]),
        ("Python Developer", "Contract, C2C accepted, 12+ months.", ["contract"]),
        ("Python Developer", "Duration: 6 months contract-to-hire", ["contract_to_hire"]),
        ("Python Developer - C2H", "", ["contract_to_hire"]),
        ("Python Developer", "Contract to perm after six months.", ["contract_to_hire"]),
        ("Senior Python Engineer (Contract)", "", ["contract"]),
        ("Python Developer (6-month contract)", "", ["contract"]),
        ("Python Developer \u2013 Full Time \u2013 Remote", "", ["full_time"]),
        ("Software Engineering Intern (Summer 2027)", "", ["internship"]),
        ("Python Developer", "Part-time role, 20 hours a week.", ["part_time"]),
        ("Python Developer", "This is a temporary assignment for 3 months.", ["temporary"]),
        ("Python Developer", "Direct hire opportunity with our client.", ["full_time"]),
        ("Python Developer", "This is not a contract role. Full-time position.", ["full_time"]),
        # Words that only look like a type.
        ("Python Developer", "Benefits apply to full-time employees.", None),
        (
            "Python Developer",
            "W2 contract via a partner, 40 hrs/week, full-time hours.",
            ["contract"],
        ),
        ("Software Engineer, Internal Tools", "Our Internal Tools team builds admin apps.", None),
        ("International Sales Associate", "Sell to international buyers.", None),
        ("Intern Program Manager", "Run our summer program.", None),
        ("Analyst", "You will join our contract management team.", None),
        ("Analyst", "Partner with the contracts team on renewals.", None),
        ("Contract Manager", "Negotiate vendor terms.", None),
        ("Python Developer", "You must live in Texas (state agency contract requirement).", None),
        ("Python Developer", "Support our government contract with the Army.", None),
        ("Python Developer", "We won't work with C2C or 1099 contractors.", None),
        ("Python Developer", "US citizens and Permanent Residents only.", None),
        ("Python Developer", "Duration: 12 months", None),
        ("Python Developer", "No full-time roles at this time.", None),
        # About the team's benefits or a "no" answer, not this job (trap pass 3, 10 Dec 2026).
        ("Python Developer", STAFF_BENEFITS, None),
        ("Python Developer", "Full-time employee: no.", None),
        # A full-time employee job said mid-sentence (trap pass 4, 10 Dec 2026).
        (
            "Python Developer",
            "We are hiring a full-time employee for our Dallas office.",
            ["full_time"],
        ),
        ("Python Developer", "Position: Full-time employee.", ["full_time"]),
        (
            "Python Developer",
            "This role is a full-time employee position with benefits.",
            ["full_time"],
        ),
        ("Python Developer", "Join as a full-time employee.", ["full_time"]),
        # In a W2 contract job these are about the staff, a question or a "no" (review of pass 4).
        *(
            ("Python Developer", f"Contract, W2 $60/hr. {line}", ["contract"])
            for line in (
                "Full-time employee referral bonus available.",
                "Full-time employee? No, this is a contract.",
                "As a full-time employee benefit, you get free lunch.",
                "Is a full-time employee required? No.",
                "Type: Full-time employee referral program",
                "You will not be hired as a full-time employee.",
                # "N/A" after a dash or in brackets answers no, like ": n/a" (pass 5).
                "Employment: Full-time employee - N/A",
                "Employment: Full-time employee \u2013 N/A",
                "Employment: Full-time employee (N/A)",
                "Employment: Full-time employee - not applicable",
            )
        ),
        # A "no" in the next clause is about something else (pass 5).
        (
            "Python Developer",
            "We are hiring a full-time employee; no relocation needed.",
            ["full_time"],
        ),
        (
            "Python Developer",
            f"Contract, C2C $85/hr. {STAFF_BENEFITS}",
            ["contract"],
        ),
        ("Python Developer", "Contract, C2C $85/hr. Full-time employee: no.", ["contract"]),
        # A full-time job paid only as C2C or 1099 is a contradiction: unknown, never a guess.
        ("Python Developer", "Full-time, C2C only.", None),
        ("Python Developer", "Permanent role; only corp-to-corp.", None),
    ],
)
def test_co_ing_10_employment_type_from_the_title_and_text(
    title: str, text: str, expected: list[str] | None
) -> None:
    assert read(title, text) == expected


def test_co_ing_10_the_text_fact_quotes_its_sentence() -> None:
    fact = to_facts(job("Data Engineer", "Build pipelines. This is a 6-month contract role."))
    assert fact["employment_type"] == {
        "value": ["contract"],
        "quote": "This is a 6-month contract role.",
        "source": "rules",
        "confidence": 0.9,
    }


def test_co_ing_10_the_board_field_wins_over_the_text() -> None:
    fact = to_facts(job("Dev", "Contract role.", employment="Full-time"))["employment_type"]
    assert (fact["value"], fact["source"]) == ("full_time", "source_field")
    # A board word we cannot read falls back to the text.
    fact = to_facts(job("Dev", "Contract role.", employment="Permanent"))["employment_type"]
    assert (fact["value"], fact["quote"]) == (["contract"], "Contract role.")


# Gold set: 145 fictional postings with hand labels from the old app. labels.named holds the
# types the posting offers; labels.either_types the unclear ones (neither right nor wrong).
POSTINGS: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "job_texts.json").read_text()
)["postings"]
_LABEL = {
    "Full-time": "full_time",
    "Part-time": "part_time",
    "Contract": "contract",
    "Contract-to-hire": "contract_to_hire",
}


def _labelled(posting: dict[str, Any], key: str) -> set[str]:
    return {_LABEL[n] for n in posting["labels"][key] if n in _LABEL}


def test_co_ing_10_gold_set_employment_type_precision() -> None:
    right = wrong = missed = 0
    errors = []
    for p in POSTINGS:
        # Internship and temporary have no labels in this set, so they are not counted.
        got = set(read(str(p["title"]), "\n".join(p["description"])) or []) & set(_LABEL.values())
        named = _labelled(p, "named")
        right += len(got & named)
        extra = got - named - _labelled(p, "either_types")
        wrong += len(extra)
        missed += len(named - got)
        errors += [(p["id"], t) for t in extra]
    # Measured when written: 115 right, 0 wrong, 0 missed (114 postings state a type).
    assert right / (right + wrong) >= 0.95, errors
    assert right / (right + missed) >= 0.9


HOSTILE = [
    "full-time " * 20_000,
    "contract " * 22_000,
    "W2 contract " * 16_000,
    "Employment type: " * 11_000,
    "no " * 66_000,
    "a" * 200_000,
    "contract" + " " * 200_000 + "role",
    "\n" * 200_000,
    "." * 200_000,
]


@pytest.mark.parametrize("text", HOSTILE, ids=lambda t: repr(t[:16]))
def test_co_ing_11_hostile_text_is_read_quickly(text: str) -> None:
    assert best_cpu_seconds(lambda: employment_type(text[:300], text, None), limit=0.5) < 0.5

"""CO-SRCH-01 / CO-TAX-01: years of experience and the least degree a posting asks for, from its own
words. Unknown when nothing clear is said. Made-up postings."""

import pytest

from careeros_api.jobs.requirements import education, years_experience
from tests.support.timing import best_cpu_seconds


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Requirements: 5+ years of experience with Python.", 5),
        ("Requirements:\n5+ years of experience with Python.\nAbout us\n9 years of experience.", 5),
        ("You must have 3-5 years of professional experience in sales.", 3),
        ("At least 7 years' experience building APIs.", 7),
        ("Minimum 2 years of relevant work experience.", 2),
        ("Candidates need 8 or more years of hands-on experience.", 8),
        (
            "Required: 10+ years of software experience. You have 4+ years of Go experience.",
            4,
        ),
        ("Our founders bring 30 years of experience. 4+ years of SQL required.", 4),
        ("The company has 15 years of experience.", None),
        ("We have 12 years of experience in this market.", None),
        ("You have 4+ years of Go experience.", 4),
        ("Nice to have: 8+ years of experience with Rust.", None),
        ("Founded 12 years ago, we grow fast.", None),
        ("No experience needed.", None),
        ("", None),
    ],
)
def test_years_experience_is_the_smallest_stated_minimum(text: str, value: int | None) -> None:
    fact = years_experience(text)
    assert fact["value"] == (value if value is not None else "unknown")
    if value is not None:
        assert fact["source"] == "rules"
        assert "year" in fact["quote"]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Bachelor's degree in Computer Science required.", "bachelor"),
        ("A Bachelor's or Master's degree is required.", "bachelor"),
        ("Master's degree in statistics required.", "master"),
        ("PhD in a quantitative field required.", "doctorate"),
        ("Associate degree is required.", "associate"),
        ("High school diploma or GED required.", "high_school"),
        ("Our CEO has a PhD in physics. A bachelor's degree is required.", "bachelor"),
        ("Founded by PhD researchers. We need a strong Python engineer.", None),
        ("Bachelor's degree or equivalent experience required.", None),
        ("Bachelor's degree or related experience.", None),
        ("Master's preferred; bachelor's required.", "bachelor"),
        ("BS in Computer Science required.", "bachelor"),
        ("Requirements:\n- BS in Computer Science", "bachelor"),
        ("Requirements:\n- BS in Computer Science\nAbout us\nPhD founders", "bachelor"),
        ("MBA required.", "master"),
        ("Must have an MS Office licence.", None),
        ("A degree in CS.", None),
        ("Master's degree preferred.", None),
        ("We value learning.", None),
    ],
)
def test_education_is_the_lowest_degree_the_posting_asks_for(text: str, value: str | None) -> None:
    assert education(text)["value"] == (value if value is not None else "unknown")


def test_hostile_text_is_read_in_bounded_time() -> None:
    hostile = ("9" * 5000 + " years " * 3000 + "bachelor " * 3000 + "1 - " * 5000) * 4
    assert best_cpu_seconds(lambda: years_experience(hostile), limit=0.5) < 0.5
    assert best_cpu_seconds(lambda: education(hostile), limit=0.5) < 0.5

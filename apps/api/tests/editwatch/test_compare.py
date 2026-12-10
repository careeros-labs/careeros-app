"""N8: what changed in a posting since the person applied, in key fields only (pay, workplace,
tax terms, open or closed). Small wording changes are not changes. Fictional postings only."""

import time
from typing import Any

import pytest

from careeros_api.editwatch.compare import posting_changes

TITLE = "Java Developer"
APPLIED = (
    "Example Bank needs a Java Developer. Rate: $70-75/hr C2C. Hybrid, 2 days a week in Dallas, TX."
)


def changes(
    before: str, now: str, status: str = "active", title: str = TITLE, board_paused: bool = False
) -> list[Any]:
    found = posting_changes(
        {"title": TITLE, "text": before}, title, now, status, board_paused=board_paused
    )
    assert found is not None
    return [(c.field, c.before, c.after, c.before_quote, c.after_quote) for c in found]


def test_n8_a_rate_range_that_is_removed_is_quoted_before_and_now_not_stated() -> None:
    now = "Example Bank needs a Java Developer. Hybrid, 2 days a week in Dallas, TX."
    assert changes(APPLIED, now) == [
        ("pay", "$70-75/hr", None, "Rate: $70-75/hr C2C.", None),
        ("tax_terms", "C2C", None, "Rate: $70-75/hr C2C.", None),
    ]


def test_n8_a_lower_rate_is_a_change() -> None:
    now = APPLIED.replace("$70-75/hr", "$65/hr")
    assert changes(APPLIED, now)[0][:3] == ("pay", "$70-75/hr", "$65/hr")


def test_n8_hybrid_that_became_onsite_is_quoted() -> None:
    now = APPLIED.replace("Hybrid, 2 days a week", "Onsite 5 days a week")
    assert changes(APPLIED, now) == [
        (
            "workplace",
            "hybrid",
            "onsite",
            "Hybrid, 2 days a week in Dallas, TX.",
            "Onsite 5 days a week in Dallas, TX.",
        )
    ]


def test_n8_no_c2c_added_is_a_tax_term_change() -> None:
    before = "Java Developer, Dallas. Rate: $70/hr. W2 or C2C."
    now = "Java Developer, Dallas. Rate: $70/hr. W2 only, no C2C."
    assert changes(before, now) == [
        ("tax_terms", "C2C, W2", "No C2C", "W2 or C2C.", "W2 only, no C2C.")
    ]


def test_n8_a_tax_term_added_later_quotes_the_sentence_that_changed() -> None:
    before = "Java Developer, Dallas. W2 or C2C."
    now = "Java Developer, Dallas. W2 or C2C. Update: no C2C."
    assert changes(before, now)[0][3:] == ("W2 or C2C.", "Update: no C2C.")


def test_n8_only_wording_changed_shows_nothing() -> None:
    now = (
        "Example Bank is hiring a Java Developer! Rate: $70 - 75 per hour C2C. "
        "Hybrid (2 days a week) in Dallas, Texas."
    )
    assert changes(APPLIED, now) == []


def test_n8_a_paused_board_is_never_read_as_a_closed_posting() -> None:
    assert changes(APPLIED, APPLIED, status="expired", board_paused=True) == []


def test_n8_a_closed_posting_is_a_status_change() -> None:
    assert changes(APPLIED, APPLIED, status="expired") == [("status", "open", "closed", None, None)]


def test_n8_a_trimmed_current_text_is_not_read_as_everything_removed() -> None:
    assert changes(APPLIED, "", status="expired") == [("status", "open", "closed", None, None)]


def test_n8_without_a_copy_from_applying_there_is_nothing_to_compare() -> None:
    assert posting_changes(None, TITLE, APPLIED, "expired") is None


def test_n8_tax_terms_in_the_title_count() -> None:
    before = "Data role in Dallas."
    assert changes(before, before, title="Java Developer (W2 only)")[0][:3] == (
        "tax_terms",
        None,
        "W2 only",
    )


HOSTILE = [
    "$1 " * 66_000,
    "hybrid remote onsite " * 10_000,
    "no C2C W2 1099 " * 13_000,
    "a" * 200_000,
    "." * 200_000,
]


@pytest.mark.parametrize("text", HOSTILE, ids=lambda t: repr(t[:16]))
def test_n8_hostile_text_is_compared_quickly(text: str) -> None:
    # The best of 3 CPU-time runs: a busy machine must not fail this, while slow backtracking
    # (slow every run) still does.
    best = float("inf")
    for _ in range(3):
        started = time.process_time()
        posting_changes({"title": TITLE, "text": text}, TITLE, text[::-1], "active")
        best = min(best, time.process_time() - started)
    assert best < 0.5

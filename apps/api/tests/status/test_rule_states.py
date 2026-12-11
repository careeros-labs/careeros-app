"""CO-USR-03: a rule changes a clock only while it is in force. Proposed, final-but-not-in-force,
court-blocked and expired rules never change a number; the ones not yet in force show as a dated
sentence next to the clock. Every rule here is fictional except the shipped file's own."""

from datetime import date
from typing import Any

import pytest

from careeros_api.status.clocks import (
    STATES,
    in_force_value,
    not_in_force_notes,
    rule_notices,
)
from careeros_api.status.grace import grace
from careeros_api.status.rules_file import rules

GRACE = "h1b_grace_days"


def grace_rules(proposal_state: str, today_state: str = "in_force") -> list[dict[str, Any]]:
    return [
        {"id": "grace_60", "state": today_state, "sets": {GRACE: 60}, "note": "Was 60 days."},
        {
            "id": "grace_end",
            "state": proposal_state,
            "date": "2026-09-11",
            "sets": {GRACE: 0},
            "note": "A proposal would end this grace period.",
            "source": "Example notice",
            "source_url": "https://example.com/notice",
            "checked_on": None,
        },
    ]


@pytest.mark.parametrize("state", ["proposed", "final_not_in_force", "court_blocked", "expired"])
def test_co_usr_03_a_rule_not_in_force_never_changes_a_clock(state: str) -> None:
    days = in_force_value(grace_rules(state), GRACE)
    found = grace(date(2027, 1, 4), None, date(2027, 1, 10), days)
    assert found is not None
    assert (days, found.total_days, found.ends_on) == (60, 60, date(2027, 3, 5))


def test_co_usr_03_the_state_decides_not_the_order() -> None:
    assert in_force_value(grace_rules("in_force", today_state="expired"), GRACE) == 0


def test_co_usr_03_none_or_two_rules_in_force_for_one_value_fail_loudly() -> None:
    with pytest.raises(ValueError, match=GRACE):
        in_force_value(grace_rules("in_force"), GRACE)
    with pytest.raises(ValueError, match=GRACE):
        in_force_value([], GRACE)


def test_co_usr_03_a_rule_not_yet_in_force_is_a_dated_sentence_an_expired_one_is_gone() -> None:
    assert not_in_force_notes(grace_rules("proposed"), GRACE) == [
        "A proposal would end this grace period."
    ]
    assert not_in_force_notes(grace_rules("expired"), GRACE) == []


def test_co_usr_03_the_shipped_rules_are_well_formed_and_the_grace_proposal_stays_a_proposal() -> (
    None
):
    shipped = rules()["rules"]
    for rule in shipped:
        assert rule["state"] in STATES, rule["id"]
        if rule["state"] != "in_force":  # a dated sentence, never a number
            date.fromisoformat(rule["date"])
            assert rule["note"], rule["id"]
    for name in (GRACE, "opt_unemployment_days", "stem_unemployment_days"):
        in_force_value(shipped, name)  # exactly one in force each
    assert in_force_value(shipped, GRACE) == 60
    proposal = next(r for r in shipped if r["id"] == "h1b_grace_end_proposed")
    assert (proposal["state"], proposal["sets"]) == ("proposed", {GRACE: 0})


def test_co_usr_03_the_not_yet_in_force_rules_become_dated_info_cards() -> None:
    cards = rule_notices(grace_rules("proposed") + grace_rules("expired")[1:])
    assert [c.state for c in cards] == ["proposed"]  # in force and expired rules make no card
    assert cards[0].published == date(2026, 9, 11)
    assert cards[0].note == "A proposal would end this grace period."


def test_co_usr_03_the_status_page_lists_the_shipped_proposal_and_its_source_link() -> None:
    [card] = rule_notices(rules()["rules"])
    assert (card.id, card.state) == ("h1b_grace_end_proposed", "proposed")
    assert card.source_url.startswith("https://www.federalregister.gov/")

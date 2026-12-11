"""CO-USR-02/03/05: the matching rules file has the book's shape (statuses, answers, rules with a
state, source link and check date); only a rule in force reaches matching; a rule that touches a
status asks that status again when it changes state. Fictional rules except the shipped file."""

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from careeros_api.status import clocks
from careeros_api.status.clocks import rule_notices
from careeros_api.status.rule_changes import last_change_for, last_change_of
from careeros_api.status.rules_file import rules as clock_rules
from careeros_api.status.rules_schema import StatusClocksFile, WorkStatusFile
from careeros_api.status.work_rules import file, table
from tests.status.test_rules_schema import load

VERDICT = {"allowed": "allowed", "conditional": "check", "blocked": "not_allowed"}


def proposal(**more: Any) -> dict[str, Any]:
    return {
        "id": "us.example.proposal",
        "state": "proposed",
        "date": "2026-11-01",
        "affects_status": ["h1b"],
        "source": "Example notice",
        "source_url": "https://example.com/notice",
        "checked_on": None,
        "note": "A proposal would shut the H-1B out of every job. Not in force.",
        **more,
    }


def test_co_usr_02_every_status_names_the_rule_in_force_behind_each_answer() -> None:
    data = file()
    WorkStatusFile.model_validate(data)
    in_force = {r["id"] for r in data["rules"] if r["state"] == "in_force"}
    assert {s["code"] for s in data["statuses"]} >= {"citizen", "h1b", "stem_opt", "other"}
    for status in data["statuses"]:
        assert {c["rule"] for c in status["work_types"].values()} <= in_force


def test_co_usr_02_a_status_points_at_clocks_and_duties_that_exist() -> None:
    clocks = load("status_clocks.json")
    for status in file()["statuses"]:
        assert set(status["clocks"]) <= set(clocks["clocks"]), status["code"]
        assert set(status["duties"]) <= set(clocks), status["code"]


def test_co_usr_02_the_matching_table_keeps_the_old_verdict_words() -> None:
    data = file()
    got = table(data)
    for status in data["statuses"]:
        for kind, cell in status["work_types"].items():
            assert got["rules"][status["code"]][kind]["verdict"] == VERDICT[cell["answer"]]
    rule = next(r for r in data["rules"] if r["id"] == "us.h1b.work_types")
    assert got["sources"]["h1b"] == {"name": rule["source"], "url": rule["source_url"]}
    assert got["needs_sponsorship"] == ["h1b", "opt", "stem_opt"]
    assert got["statuses"]["stem_opt"] == "F-1 STEM OPT"


def test_co_usr_03_a_proposed_rule_never_changes_a_verdict() -> None:
    data = file()
    more = copy.deepcopy(data)
    more["rules"].append(proposal())
    more["rules"].append(proposal(id="us.example.blocked", state="court_blocked"))
    assert table(more) == table(data)


def test_co_usr_03_an_answer_cannot_lean_on_a_rule_that_is_not_in_force() -> None:
    data = copy.deepcopy(file())
    data["rules"].append(proposal())
    data["statuses"][0]["work_types"]["w2"]["rule"] = "us.example.proposal"
    with pytest.raises(ValidationError, match="not in force"):
        WorkStatusFile.model_validate(data)


def test_co_usr_03_a_rule_not_in_force_needs_a_date_and_a_note() -> None:
    data = copy.deepcopy(file())
    data["rules"].append(proposal(note=None))
    with pytest.raises(ValidationError, match="needs a date and a note"):
        WorkStatusFile.model_validate(data)


def test_co_usr_03_the_h1b_cap_fee_is_a_proposal_with_the_books_source() -> None:
    [fee] = [r for r in file()["rules"] if r["id"] == "us.h1b.cap_fee_proposed"]
    assert fee["state"] == "proposed"
    assert "$103,265" in fee["note"]
    assert "Not in force; comments closed 24 Sep 2026." in fee["note"]
    # the source does not say when it could start or name F-1 change of status: we do not either
    assert "2027" not in fee["note"]
    assert "change of status" not in fee["note"]
    assert fee["source_url"] == (
        "https://www.govinfo.gov/content/pkg/FR-2026-08-25/html/2026-17324.htm"
    )
    assert fee["checked_on"] is None  # nobody opened the page


def test_co_usr_03_the_status_page_lists_the_fee_and_the_grace_proposal() -> None:
    cards = rule_notices(clock_rules()["rules"] + file()["rules"])
    assert {c.id for c in cards} == {"h1b_grace_end_proposed", "us.h1b.cap_fee_proposed"}
    fee = next(c for c in cards if c.id == "us.h1b.cap_fee_proposed")
    assert (fee.state, fee.published) == ("proposed", date(2026, 8, 25))


def test_co_usr_05_every_rule_says_which_statuses_it_touches() -> None:
    shipped = clock_rules()["rules"]
    StatusClocksFile.model_validate(load("status_clocks.json"))
    assert {r["id"]: r["affects_status"] for r in shipped} == {
        "h1b_grace_60": ["h1b"],
        "h1b_grace_end_proposed": ["h1b"],
        "opt_unemployment_90": ["opt"],
        "stem_unemployment_150": ["stem_opt"],
        # CPT and TN/E-3 have no status code of their own yet: "other".
        "cpt_full_time_12": ["other"],
        "tn_e3_grace_60": ["other"],
    }
    codes = {s["code"] for s in file()["statuses"]}
    for rule in [*shipped, *file()["rules"]]:
        assert set(rule["affects_status"]) <= codes, rule["id"]


def test_co_usr_05_the_last_change_is_per_status() -> None:
    rules = [
        {"id": "a", "state": "proposed", "date": "2026-09-11", "affects_status": ["h1b"]},
        {"id": "b", "state": "proposed", "date": "2026-10-02", "affects_status": ["opt"]},
        {"id": "c", "state": "in_force", "affects_status": ["opt"]},
    ]
    assert last_change_of(rules, "h1b") == date(2026, 9, 11)
    assert last_change_of(rules, "opt") == date(2026, 10, 2)
    assert last_change_of(rules, "citizen") is None
    assert last_change_of(rules) == date(2026, 10, 2)


def test_co_usr_05_the_shipped_rules_have_a_last_change_for_a_status_that_is_touched() -> None:
    assert last_change_for("h1b") == date(2026, 9, 11)  # the grace proposal
    assert last_change_for("opt") == date(2026, 8, 25)  # the fee proposal
    assert last_change_for("citizen") is None
    assert last_change_for(None) is None


def test_co_usr_02_a_checked_on_is_null_in_the_matching_file_too() -> None:
    raw = json.dumps(load("work_status_us.json"))
    assert '"checked_on": "' not in raw  # nobody opened these pages yet


def test_co_usr_08_no_ai_code_can_reach_a_status_date_or_the_work_status() -> None:
    """Raw status values never go to a model: every file that talks to the AI provider stays clear
    of the status code, the status tables and the saved work status."""
    src = Path(clocks.__file__).resolve().parents[1]
    talks = [p for p in src.rglob("*.py") if "anthropic" in p.read_text()]
    assert {p.name for p in talks} >= {"ai.py", "ai_budget.py"}
    for path in talks:
        text = path.read_text()
        for word in ("careeros_api.status", "status_dates", "status_unemployment", "work_status"):
            assert word not in text, f"{path.name} mentions {word}"
        assert "money_profile" not in text, path.name

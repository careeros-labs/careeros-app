"""The autopilot rules fixed in code: who may do what, which jobs qualify, caps, and first steps."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest

from careeros_api.autopilot.policy import (
    NEEDS_CLICK,
    NEVER,
    POLICY,
    authorize,
    blocked,
    eligible,
    first_step,
    pick,
)
from careeros_api.autopilot.schemas import AutopilotSettingsIn
from careeros_api.jobs.schemas import (
    CompanyOut,
    EmploymentFact,
    FitOut,
    JobCard,
    LevelFact,
    QualityFlagOut,
    RequisitionOut,
    TaxTermsFact,
    TextFact,
)

NOW = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
CAREFUL = AutopilotSettingsIn(mode="careful")
COMPANY_IDS = {name: uuid7() for name in ("Example Bank", "Lina Labs")}
EXAMPLE_BANK = COMPANY_IDS["Example Bank"]


def card(**changes: Any) -> JobCard:
    company = changes.pop("company", "Example Bank")
    values: dict[str, Any] = {
        "id": uuid7(),
        "title": "Java Developer",
        "company": CompanyOut(
            id=COMPANY_IDS[company], name=company, kind="employer", kind_quote=None
        )
        if company
        else None,
        "company_as_given": TextFact(),
        "locations": [],
        "workplace": None,
        "workplace_quote": None,
        "employment_type": EmploymentFact(),
        "level": LevelFact(),
        "tax_terms": TaxTermsFact(),
        "pay": None,
        "end_client": TextFact(),
        "posted_at": NOW - timedelta(days=2),
        "first_seen_at": NOW - timedelta(days=2),
        "fit": FitOut(score=90, label="excellent", reasons=[]),
        "closed": False,
        "my_application": None,
        "apply_url": "https://jobs.example.com/1/apply",
        "quality_flags": [],
    }
    return JobCard(**(values | changes))


def test_co_app_05_never_actions_are_refused_for_everyone_even_on_a_click() -> None:
    assert set(NEVER) == {"live_submit", "solve_captcha", "type_password", "use_linkedin_account"}
    for action in NEVER:
        assert POLICY[action] == "never"
        for by in ("user", "worker", "ai"):
            assert authorize(action, by=by, clicked=True) == "CareerOS never does this."


def test_co_app_05_submit_send_and_upload_need_the_users_own_click() -> None:
    assert set(NEEDS_CLICK) == {"submit_application", "send_email", "upload_document"}
    for action in NEEDS_CLICK:
        assert authorize(action, by="user", clicked=True) is None
        assert authorize(action, by="user", clicked=False) is not None
        assert authorize(action, by="worker", clicked=True) is not None
        assert authorize(action, by="ai", clicked=True) is not None


def test_co_app_05_preparing_is_allowed_and_an_unknown_action_is_refused() -> None:
    assert authorize("prepare_application", by="worker", clicked=False) is None
    assert authorize("pay_a_fee", by="user", clicked=True) == "CareerOS never does this."


@pytest.mark.parametrize(
    ("changes", "fits"),
    [
        ({}, True),
        ({"fit": FitOut(score=70, label="good", reasons=[])}, True),
        ({"fit": FitOut(score=55, label="fair", reasons=[])}, False),
        ({"fit": None}, False),
        ({"closed": True}, False),
        ({"posted_at": NOW - timedelta(days=15)}, False),
        ({"posted_at": None, "first_seen_at": NOW - timedelta(days=15)}, False),
        ({"posted_at": NOW - timedelta(days=13)}, True),
    ],
)
def test_co_app_12_a_job_qualifies_on_fit_and_posting_age(
    changes: dict[str, Any], fits: bool
) -> None:
    assert eligible(card(**changes), CAREFUL, NOW) is fits


def test_co_app_12_excellent_minimum_leaves_out_good_jobs() -> None:
    strict = CAREFUL.model_copy(update={"min_fit": "excellent"})
    assert not eligible(card(fit=FitOut(score=70, label="good", reasons=[])), strict, NOW)


def test_co_app_12_the_tax_term_allow_list_needs_a_stated_matching_term() -> None:
    c2c_only = CAREFUL.model_copy(update={"tax_terms": ["c2c"]})
    assert eligible(card(tax_terms=TaxTermsFact(value=["corp_to_corp_ok"])), c2c_only, NOW)
    assert not eligible(card(tax_terms=TaxTermsFact(value=["w2_only"])), c2c_only, NOW)
    # Not stated is not allowed: an unknown never counts as a yes.
    assert not eligible(card(), c2c_only, NOW)
    assert eligible(card(), CAREFUL, NOW)


def test_co_app_12_scam_signs_and_hidden_companies_are_blocked_with_a_reason() -> None:
    scam = QualityFlagOut(
        code="asks_fee", level="high", reason="It asks you to pay.", quote="pay $50 to start"
    )
    check = QualityFlagOut(
        code="ghost_evergreen", level="check", reason="Always open.", quote="talent pool"
    )
    said = blocked(card(quality_flags=[scam]))
    assert said is not None
    code, reason = said
    assert code == "possible_scam"
    assert "It asks you to pay." in reason
    assert "pay $50 to start" in reason
    assert blocked(card(quality_flags=[check])) is None
    hidden = blocked(card(company=None))
    assert hidden is not None
    assert hidden[0] == "hidden_company"
    assert blocked(card(company=None, company_as_given=TextFact(value="Example Bank"))) is None
    assert blocked(card()) is None


def test_co_auto_15_pick_keeps_the_daily_and_per_company_caps() -> None:
    settings = CAREFUL.model_copy(update={"daily_cap": 3, "company_cap": 2})
    jobs = [card(company="Example Bank") for _ in range(3)] + [card(company="Lina Labs")]
    picked, note = pick(jobs, settings, used_today=0, by_company=Counter())
    assert [c.id for c in picked] == [jobs[0].id, jobs[1].id, jobs[3].id]
    assert note == "Some jobs wait for another day: at most 2 a day at one company."
    picked, note = pick(jobs, settings, used_today=2, by_company=Counter())
    assert [c.id for c in picked] == [jobs[0].id]
    assert note == "Daily cap reached: at most 3 a day."
    picked, _ = pick(jobs, settings, used_today=0, by_company=Counter({str(EXAMPLE_BANK): 2}))
    assert [c.id for c in picked] == [jobs[3].id]


def test_co_app_09_pick_takes_one_posting_of_the_same_opening() -> None:
    opening = RequisitionOut(id=uuid7(), copies=2, first_seen_at=NOW, repost_count=0)
    jobs = [card(requisition=opening, company="Example Bank"), card(requisition=opening)]
    picked, _ = pick(jobs, CAREFUL, used_today=0, by_company=Counter())
    assert [c.id for c in picked] == [jobs[0].id]


def test_co_app_07_a_sensitive_question_or_no_apply_link_needs_the_user() -> None:
    assert first_step(card(), {})[:2] == ("ready_for_you", "ready")
    state, code, reason = first_step(card(), {"citizenship": {"value": "usc"}})
    assert (state, code) == ("needs_you", "legal_question")
    assert "citizenship" in reason
    assert first_step(card(), {"clearance": {"value": "unknown"}})[0] == "ready_for_you"
    assert first_step(card(apply_url=None), {})[:2] == ("needs_you", "no_apply_link")

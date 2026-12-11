"""Fit: parts, the employment-type cap, unknowns halfway, labels, and keyword weight."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.service import job_card
from careeros_api.matching import score
from careeros_api.matching.fit import weights
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

PREFS: dict[str, Any] = {
    "titles": ["Java Developer"],
    "skills": ["Spring Boot", "Java"],
    "employment_types": ["contract"],
    "tax_terms": ["c2c"],
    "workplace": "remote_preferred",
    "work_status": "green_card",
    "level_floor": "mid_level",
    "level_ceiling": "senior",
    "rate_floors": [
        {"tax_term": "c2c", "amount": "75.00", "currency": "USD", "period": "hour"},
        {"tax_term": "w2", "amount": "62.00", "currency": "USD", "period": "hour"},
    ],
}
JAVA_FACTS: dict[str, Any] = {
    "employment_type": {"value": ["contract"]},
    "tax_terms": {"value": ["c2c", "w2"]},
    "workplace": "remote",
    "level": {"value": "senior"},
    "pay": {"min": None, "max": {"amount": "85", "currency": "USD", "period": "hour"}},
}


def reasons(prefs: dict[str, Any], facts: dict[str, Any]) -> dict[str, str]:
    result = score(prefs, "Senior Java Developer", "Java and Spring Boot services.", facts)
    return {part.name: part.status for part in result.parts}


def test_co_fit_01_a_job_that_matches_everything_is_excellent() -> None:
    result = score(PREFS, "Senior Java Developer", "Java and Spring Boot services.", JAVA_FACTS)
    assert result.score == 100
    assert result.label == "excellent"
    pay = next(p for p in result.parts if p.name == "pay")
    assert pay.reason == "Pays up to 85 USD per hour, C2C."


def test_co_fit_01_unknown_facts_score_halfway_and_say_check() -> None:
    result = score(PREFS, "Senior Java Developer", "Java and Spring Boot.", {})
    statuses = {p.name: p.status for p in result.parts}
    assert statuses == {
        "title": "match",
        "skills": "match",
        "employment_type": "check",
        "tax_terms": "check",
        "workplace": "check",
        "pay": "check",
        "eligibility": "check",
        "level": "check",
    }
    assert result.score == 69


def test_co_fit_01_an_excluded_employment_type_caps_the_score() -> None:
    facts = JAVA_FACTS | {"employment_type": {"value": ["full_time"]}}
    result = score(PREFS, "Senior Java Developer", "Java and Spring Boot services.", facts)
    assert result.score == 40
    assert result.label == "low"
    capped = next(p for p in result.parts if p.name == "employment_type")
    assert capped.reason.startswith("Capped at 40: ")


@pytest.mark.parametrize(
    ("facts", "part", "status"),
    [
        (
            JAVA_FACTS | {"pay": {"max": {"amount": "60", "currency": "USD", "period": "hour"}}},
            "pay",
            "check",
        ),
        (
            JAVA_FACTS
            | {"pay": {"max": {"amount": "120000", "currency": "USD", "period": "year"}}},
            "pay",
            "check",
        ),
        (JAVA_FACTS | {"workplace": "onsite"}, "workplace", "check"),
        (JAVA_FACTS | {"tax_terms": {"value": ["w2_only"]}}, "tax_terms", "miss"),
    ],
)
def test_co_fit_01_each_part_reads_the_facts(facts: dict[str, Any], part: str, status: str) -> None:
    assert reasons(PREFS, facts)[part] == status


@pytest.mark.parametrize(
    ("wanted", "stated", "status"),
    [
        (["w2"], ["w2_only"], "match"),
        (["c2c"], ["corp_to_corp_ok"], "match"),
        (["c2c"], ["no_c2c"], "miss"),
        (["c2c"], ["w2_only"], "miss"),
    ],
)
def test_co_fit_01_a_posting_s_tax_wording_counts_as_the_term_it_names(
    wanted: list[str], stated: list[str], status: str
) -> None:
    facts = JAVA_FACTS | {"tax_terms": {"value": stated}}
    assert reasons(PREFS | {"tax_terms": wanted}, facts)["tax_terms"] == status


def test_co_fit_01_remote_only_misses_an_onsite_job() -> None:
    prefs = PREFS | {"workplace": "remote_only"}
    assert reasons(prefs, JAVA_FACTS | {"workplace": "onsite"})["workplace"] == "miss"


def level_part(prefs: dict[str, Any], level: str | None) -> tuple[str, str]:
    result = score(prefs, "Engineer", "", JAVA_FACTS | {"level": {"value": level}})
    part = next(p for p in result.parts if p.name == "level")
    return part.status, part.reason


@pytest.mark.parametrize(
    ("level", "status", "reason"),
    [
        ("mid_level", "match", "Level mid level is in your range: mid level to senior."),
        ("senior", "match", "Level senior is in your range: mid level to senior."),
        ("junior", "check", "Level junior is 1 step below your range: mid level to senior."),
        (
            "entry_level",
            "miss",
            "Level entry level is 2 steps below your range: mid level to senior.",
        ),
        ("staff", "check", "Level staff is 1 step above your range: mid level to senior."),
        ("principal", "miss", "Level principal is 2 steps above your range: mid level to senior."),
        (None, "check", "The title does not state a level."),
        (
            "manager",
            "check",
            "Manager is on another track than the internship-to-principal ladder;"
            " check it against your range: mid level to senior.",
        ),
    ],
)
def test_co_prof_05_level_range_in_below_above_and_unknown(
    level: str | None, status: str, reason: str
) -> None:
    assert level_part(PREFS, level) == (status, reason)


def test_co_prof_05_level_one_step_out_hurts_less_than_three() -> None:
    def points(level: str) -> int:
        return score(PREFS, "Engineer", "", JAVA_FACTS | {"level": {"value": level}}).score

    assert points("senior") > points("junior") > points("internship")


@pytest.mark.parametrize(
    ("prefs", "level", "expected"),
    [
        ({"level_floor": "senior", "level_ceiling": None}, "principal", ("match", "senior and up")),
        ({"level_floor": None, "level_ceiling": "junior"}, "internship", ("match", "up to junior")),
        ({"level_floor": "senior", "level_ceiling": "senior"}, "staff", ("check", ": senior.")),
    ],
)
def test_co_prof_05_level_range_may_be_open_or_unset(
    prefs: dict[str, Any], level: str, expected: tuple[str, str]
) -> None:
    status, reason = level_part(PREFS | prefs, level)
    assert status == expected[0]
    assert expected[1] in reason


def test_co_prof_05_an_unset_level_range_leaves_the_score_unchanged() -> None:
    unset = PREFS | {"level_floor": None, "level_ceiling": None}
    facts = {"level": {"value": "internship"}}
    with_level = score(unset, "Engineer", "", facts)
    without = score(unset, "Engineer", "", {})
    assert "level" not in {p.name for p in with_level.parts}
    assert with_level.score == without.score


def test_co_fit_01_every_part_has_a_weight() -> None:
    parts = {p.name for p in score(PREFS, "Engineer", "", {}).parts}
    assert parts == set(weights()["parts"])  # PREFS sets a level range


def test_co_fit_01_keywords_weigh_under_20_percent() -> None:
    parts = weights()["parts"]
    assert parts["skills"] / sum(parts.values()) < 0.2


@pytest.mark.parametrize(
    ("points", "label"),
    # CO-FIT-02 as changed on 10 Dec 2026 (fit-4): Excellent >= 95, Good 84-94, Fair 60-83.
    [(95, "excellent"), (94, "good"), (84, "good"), (83, "fair"), (60, "fair"), (59, "low")],
)
def test_co_fit_02_labels(points: int, label: str) -> None:
    from careeros_api.matching.fit import _label

    assert _label(points, weights()["labels"]) == label


@pytest.mark.anyio
async def test_co_fit_01_job_cards_show_fit_with_reasons_once_there_are_preferences(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("priya@example.com") as client:
        before = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        profile = client.post("/api/v1/profiles", json={"name": "Java"}).json()
        client.put(
            f"/api/v1/profiles/{profile['id']}/preferences",
            json=PREFS
            | {"workplace": "onsite_or_remote", "tax_terms": [], "work_status_consent": True},
        )
        after = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    assert [card["fit"] for card in before] == [None, None, None]
    java = next(card for card in after if card["title"].startswith("Java Developer"))
    assert java["fit"]["label"] in ("excellent", "good")
    by_fact = {reason["fact"]: reason for reason in java["fit"]["reasons"]}
    # The seeded Lever job says "W2 or C2C." and pays up to $85/h, above both floors.
    assert by_fact["pay"]["status"] == "match"
    assert by_fact["employment_type"]["text"] == "Employment type: contract."
    assert sum(part["points"] for part in java["fit"]["parts"]) == java["fit"]["score"]


def hourly(amount: str, *terms: str) -> dict[str, Any]:
    return {
        "tax_terms": {"value": list(terms)} if terms else None,
        "pay": {"max": {"amount": amount, "currency": "USD", "period": "hour"}},
    }


@pytest.mark.parametrize(
    ("facts", "status"),
    [
        (hourly("65", "c2c"), "miss"),
        (hourly("80", "c2c"), "match"),
        (hourly("60", "w2"), "check"),
        (hourly("55", "w2"), "miss"),
        (hourly("65", "c2c", "w2"), "match"),
        (hourly("90"), "check"),
    ],
)
def test_co_fit_01_pay_is_compared_with_the_floor_for_its_own_tax_type(
    facts: dict[str, Any], status: str
) -> None:
    assert reasons(PREFS, facts)["pay"] == status


def test_h1_short_skills_need_their_own_capitals_and_a_whole_word() -> None:
    prefs = PREFS | {"skills": ["Go", "R"]}
    office = score(prefs, "Engineer", "You will go to the office. R&D team.", {})
    real = score(prefs, "Engineer", "Services in Go; models in R.", {})
    assert {p.name: p.status for p in office.parts}["skills"] == "miss"
    assert {p.name: p.reason for p in real.parts}["skills"] == "Mentions Go, R."


@pytest.mark.parametrize(
    "text",
    [
        "Go to the office on Mondays.",
        "Hybrid role. Go to the office twice a week.",
        "C-level reporting.",
        "Strong C++ and C# background.",
    ],
)
def test_h1_short_skills_are_not_read_from_sentence_starts_or_joined_words(text: str) -> None:
    prefs = PREFS | {"skills": ["Go", "C"]}
    assert {p.name: p.status for p in score(prefs, "Engineer", text, {}).parts}["skills"] == "miss"


@pytest.mark.parametrize(
    ("skills", "text", "status", "reason"),
    [
        (["Postgres"], "Tuning PostgreSQL daily.", "match", "Mentions Postgres."),
        (
            ["Infrastructure as code"],
            "Terraform modules.",
            "match",
            "Mentions Infrastructure as code.",
        ),
        (["Java"], "Modern JavaScript only.", "miss", "None of your skills are mentioned."),
        (["Terraform"], "Infrastructure as code.", "miss", "None of your skills are mentioned."),
    ],
)
def test_co_ing_12_fit_reads_other_names_of_a_skill(
    skills: list[str], text: str, status: str, reason: str
) -> None:
    part = next(
        p
        for p in score(PREFS | {"skills": skills}, "Engineer", text, {}).parts
        if p.name == "skills"
    )
    assert (part.status, part.reason) == (status, reason)


def test_co_ing_10_a_contract_job_without_a_board_field_now_matches_a_contract_preference() -> None:
    # Greenhouse has no employment field: the type comes from the text alone.
    text = "Build Java services. This is a 6-month contract role."
    facts = to_facts(
        RawJob(source_job_id="1", title="Java Developer", url="https://e.x", text=text)
    )
    row = {
        "id": uuid7(),
        "title": "Java Developer",
        "company_id": None,
        "facts": facts,
        "posted_at": None,
        "first_seen_at": datetime.now(UTC),
        "status": "active",
        "apply_url": None,
        "requisition_id": None,
        "raw_text": text,
    }
    card = job_card(row, None, PREFS)
    assert card.fit is not None
    part = next(r for r in card.fit.reasons if r.fact == "employment_type")
    assert (part.status, part.text) == ("match", "Employment type: contract.")

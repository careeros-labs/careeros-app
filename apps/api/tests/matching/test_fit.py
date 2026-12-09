"""Fit: parts, the employment-type cap, unknowns halfway, labels, and keyword weight."""

from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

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
    "rate_floor": {"amount": "65.00", "currency": "USD", "period": "hour"},
}
JAVA_FACTS: dict[str, Any] = {
    "employment_type": {"value": ["contract"]},
    "tax_terms": {"value": ["c2c", "w2"]},
    "workplace": "remote",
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
    assert pay.reason == "Pays up to 85 USD per hour."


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
    }
    assert result.score == 73


def test_co_fit_01_an_excluded_employment_type_caps_the_score() -> None:
    facts = JAVA_FACTS | {"employment_type": {"value": ["full_time"]}}
    result = score(PREFS, "Senior Java Developer", "Java and Spring Boot services.", facts)
    assert result.score == 40
    assert result.label == "low"


@pytest.mark.parametrize(
    ("facts", "part", "status"),
    [
        (
            JAVA_FACTS | {"pay": {"max": {"amount": "60", "currency": "USD", "period": "hour"}}},
            "pay",
            "miss",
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


def test_co_fit_01_remote_only_misses_an_onsite_job() -> None:
    prefs = PREFS | {"workplace": "remote_only"}
    assert reasons(prefs, JAVA_FACTS | {"workplace": "onsite"})["workplace"] == "miss"


def test_co_fit_01_keywords_weigh_under_20_percent() -> None:
    parts = weights()["parts"]
    assert parts["skills"] / sum(parts.values()) < 0.2


@pytest.mark.parametrize(
    ("points", "label"), [(85, "excellent"), (84, "good"), (70, "good"), (55, "fair"), (54, "low")]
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
            json=PREFS | {"workplace": "onsite_or_remote", "tax_terms": []},
        )
        after = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    assert [card["fit"] for card in before] == [None, None, None]
    java = next(card for card in after if card["title"].startswith("Java Developer"))
    assert java["fit"]["label"] in ("excellent", "good")
    by_fact = {reason["fact"]: reason for reason in java["fit"]["reasons"]}
    assert by_fact["pay"]["status"] == "match"
    assert by_fact["employment_type"]["text"] == "Employment type: contract."

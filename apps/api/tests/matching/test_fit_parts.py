"""Fit parts (CO-FIT-01, the "Why not higher?" idea in the book's jobs/matching.md): each part's
points out of its max, from the same sums that make the score. Points add up to the score, maxes
to 100; a capped job has one "cap" row with the points the cap took away. Scores and labels do not
change (the gold and trap tests hold them)."""

from typing import Any

import pytest

from careeros_api.matching import score
from tests.matching.fit_accuracy import GOLD, fit_for
from tests.matching.test_fit import JAVA_FACTS, PREFS
from tests.matching.test_fit_traps import TRAPS

TITLE, TEXT = "Senior Java Developer", "Java and Spring Boot services."


def parts(facts: dict[str, Any]) -> dict[str, tuple[str, int, int]]:
    result = score(PREFS, TITLE, TEXT, facts)
    return {p.name: (p.status, p.points, p.max) for p in result.parts}


def test_co_fit_01_a_full_match_earns_every_point() -> None:
    found = parts(JAVA_FACTS)
    assert all(earned == most for _, earned, most in found.values())
    assert sum(most for _, _, most in found.values()) == 100
    assert found["title"] == ("match", 25, 25)  # 30 of the 120 weight


def test_co_fit_01_unknown_facts_earn_half_their_points() -> None:
    found = parts({})
    assert found["title"] == ("match", 25, 25)
    assert found["skills"] == ("match", 13, 13)  # 12.5 rounds up here, 12.5 of 25 below
    status, earned, most = found["workplace"]
    assert (status, abs(2 * earned - most) <= 1) == ("check", True)
    assert sum(earned for _, earned, _ in found.values()) == 69


def test_co_fit_01_a_capped_job_shows_what_the_cap_took() -> None:
    facts = JAVA_FACTS | {"employment_type": {"value": ["full_time"]}}
    result = score(PREFS, TITLE, TEXT, facts)
    assert (result.score, sum(p.points for p in result.parts), result.cap) == (40, 88, -48)


@pytest.mark.parametrize("pair", GOLD["pairs"] + TRAPS, ids=lambda pair: pair["id"])
def test_co_fit_01_parts_add_up_to_the_score_on_every_gold_and_trap_job(
    pair: dict[str, Any],
) -> None:
    fit = fit_for(pair)
    assert [(p.name, p.status) for p in fit.parts if p.name != "cap"] == [
        (r.fact, r.status) for r in fit.reasons
    ]
    assert sum(p.points for p in fit.parts) == fit.score
    assert sum(p.max for p in fit.parts) == 100
    for part in fit.parts:
        top = {"match": part.max, "check": part.max, "miss": 0}[part.status]
        bottom = {"match": part.max, "check": 0, "miss": 0}[part.status]
        if part.name == "cap":
            assert (part.status, part.max, part.points < 0) == ("miss", 0, True)
        else:
            assert bottom <= part.points <= top
    capped = any(r.text.startswith("Capped at") for r in fit.reasons)
    assert [p.name for p in fit.parts].count("cap") == int(capped)

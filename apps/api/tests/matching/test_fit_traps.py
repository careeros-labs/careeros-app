"""Hard conflicts (the blind trap set fit_traps.json, written before the fix): a posting that
refuses what the person needs (an H-1B transfer), or offers only a tax term, workplace or job
type the person does not take, is capped at Low with the posting's own words as the reason. It is
never hidden. Near misses in similar words are not capped."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.schemas import FitOut
from tests.matching.fit_accuracy import card_for, fit_for

TRAP_FILE = Path(__file__).parent / "fit_traps.json"
TRAPS: list[dict[str, Any]] = json.loads(TRAP_FILE.read_text())["pairs"]
CONFLICTS = [pair for pair in TRAPS if pair["conflict"]]
NEAR = [pair for pair in TRAPS if not pair["conflict"]]


def capped(fit: FitOut) -> list[str]:
    return [r.text for r in fit.reasons if r.status == "miss" and r.text.startswith("Capped at")]


def cites_the_posting(reason: str, text: str) -> bool:
    """A quote of the posting's own words, or the job board's own field."""
    quotes = re.findall(r"“([^”]+)”", reason)
    return any(q.rstrip(".") in text for q in quotes) or "job board" in reason


@pytest.mark.parametrize("pair", CONFLICTS, ids=[pair["id"] for pair in CONFLICTS])
def test_co_fit_01_a_hard_conflict_is_low_and_says_why_in_the_postings_words(
    pair: dict[str, Any],
) -> None:
    fit = fit_for(pair)
    assert fit.label == "low", (fit.score, [(r.fact, r.status, r.text) for r in fit.reasons])
    reasons = capped(fit)
    assert reasons, [(r.fact, r.status, r.text) for r in fit.reasons]
    assert cites_the_posting(reasons[0], pair["text"]), reasons[0]


@pytest.mark.parametrize("pair", NEAR, ids=[pair["id"] for pair in NEAR])
def test_co_fit_01_a_near_miss_is_not_capped(pair: dict[str, Any]) -> None:
    fit = fit_for(pair)
    assert capped(fit) == []
    assert fit.label != "low", (fit.score, [(r.fact, r.status, r.text) for r in fit.reasons])


def test_co_fit_01_no_w2_caps_inside_fit_but_never_reaches_the_api() -> None:
    """A new value in a response enum would break clients, so the card leaves it out."""
    pair = next(pair for pair in TRAPS if pair["id"] == "trap-18")
    card = card_for(pair)
    assert card.tax_terms.value in (None, [])
    assert card.fit is not None
    assert card.fit.label == "low"

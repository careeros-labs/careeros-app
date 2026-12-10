"""The fit gate (CO-EVAL-02): on both blind fit gold sets, a change to the matcher, weights or
skill dictionary may not lower agreement with the hand labels, raise one more trap above Low, or
lose the band order. Set 2 is the held-out number. rules/fit_accuracy.json holds the last measured
values (set 1 at the top, set 2 under held_out); it is a ratchet: after a real improvement run
`make fit-accuracy` and commit the new file, and lowering it is a visible change in review."""

import json
from typing import Any

import pytest

from tests.matching.fit_accuracy import GOLD, HELD_OUT, RESULT_FILE, measure

KEPT: dict[str, Any] = json.loads(RESULT_FILE.read_text())
# The floor as accepted with fit-4 (10 Dec 2026): lowering the JSON below it needs this test edited.
FLOOR_AGREED = 43
SETS = [(GOLD, KEPT), (HELD_OUT, KEPT["held_out"])]


@pytest.mark.parametrize(("gold", "kept"), SETS, ids=["set1", "held_out"])
def test_co_eval_01_the_gold_set_is_well_formed(gold: dict[str, Any], kept: dict[str, Any]) -> None:
    pairs = gold["pairs"]
    assert len({pair["id"] for pair in pairs}) == len(pairs)
    assert {pair["profile"] for pair in pairs} == set(gold["profiles"])
    assert all(pair["want"] == "low" for pair in pairs if pair["trap"])
    assert kept["pairs"] == len(pairs), "the gold set changed: run make fit-accuracy"


@pytest.mark.parametrize(("gold", "kept"), SETS, ids=["set1", "held_out"])
def test_co_eval_02_fit_agrees_with_the_hand_labels_no_worse_than_before(
    gold: dict[str, Any], kept: dict[str, Any]
) -> None:
    now = measure(gold)
    assert now["agreement"] >= kept["agreement"], now["misses"]
    assert set(now["traps_above_low"]) <= set(kept["traps_above_low"]), now["traps_above_low"]
    assert now["band_order_holds"] or not kept["band_order_holds"], now["labels"]


def test_co_eval_02_the_kept_floor_is_never_lowered_quietly() -> None:
    assert KEPT["agreed"] >= FLOOR_AGREED
    assert KEPT["held_out"]["agreed"] >= FLOOR_AGREED

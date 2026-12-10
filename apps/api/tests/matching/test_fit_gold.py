"""The fit gate (CO-EVAL-02, first slice): on the blind fit gold set, a change to the matcher,
weights or skill dictionary may not lower agreement with the hand labels, raise one more trap above
Low, or lose the band order. rules/fit_accuracy.json holds the last measured values; after a real
improvement run `make fit-accuracy` and commit the new file."""

import json
from typing import Any

from tests.matching.fit_accuracy import GOLD, RESULT_FILE, measure

KEPT: dict[str, Any] = json.loads(RESULT_FILE.read_text())


def test_co_eval_01_the_gold_set_is_well_formed() -> None:
    pairs = GOLD["pairs"]
    assert len({pair["id"] for pair in pairs}) == len(pairs)
    assert {pair["profile"] for pair in pairs} == set(GOLD["profiles"])
    assert all(pair["want"] == "low" for pair in pairs if pair["trap"])
    assert KEPT["pairs"] == len(pairs), "the gold set changed: run make fit-accuracy"


def test_co_eval_02_fit_agrees_with_the_hand_labels_no_worse_than_before() -> None:
    now = measure()
    assert now["agreement"] >= KEPT["agreement"], now["misses"]
    assert set(now["traps_above_low"]) <= set(KEPT["traps_above_low"]), now["traps_above_low"]
    assert now["band_order_holds"] or not KEPT["band_order_holds"], now["labels"]

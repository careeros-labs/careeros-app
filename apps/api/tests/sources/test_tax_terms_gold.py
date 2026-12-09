"""Tax terms measured on 145 labelled fictional postings. A refusal must never read as allowed, and
the tax-terms filter may rely on this fact only while precision stays at or above 0.95."""

import json
import time
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT

POSTINGS = json.loads((Path(__file__).parent.parent / "fixtures" / "job_texts.json").read_text())[
    "postings"
]
TERMS = {"c2c", "w2", "1099"}


def _read(posting: dict[str, Any]) -> set[str]:
    text = "\n".join(posting["description"])
    job = RawJob(
        source_job_id=str(posting["id"]), title=str(posting["title"]), url="https://e.x", text=text
    )
    value = to_facts(job)["tax_terms"]["value"]
    return set(value) if isinstance(value, list) else set()


def _labels(posting: dict[str, Any], key: str) -> set[str]:
    return {name.lower() for name in posting["labels"][key]} & TERMS


def test_co_tax_01_gold_set_never_reads_a_refusal_as_allowed() -> None:
    wrong = [
        (p["id"], term)
        for p in POSTINGS
        for term in {t.removesuffix("_only") for t in _read(p)} & _labels(p, "ruled_out")
    ]
    assert wrong == []


def test_co_tax_01_gold_set_precision_and_recall() -> None:
    right = wrong = missed = refused_right = refused_wrong = 0
    for p in POSTINGS:
        got = _read(p)
        allowed = {t.removesuffix("_only") for t in got} & TERMS
        right += len(allowed & _labels(p, "named"))
        wrong += len(allowed - _labels(p, "named"))
        missed += len(_labels(p, "named") - allowed)
        if got & {"no_c2c", "w2_only"}:  # W2 only also means no C2C
            refused_right += "c2c" in _labels(p, "ruled_out")
            refused_wrong += "c2c" not in _labels(p, "ruled_out")
    assert right / (right + wrong) >= 0.95
    assert refused_right / (refused_right + refused_wrong) >= 0.95
    # Recall today is 73 of 75; a rule change must not lose it.
    assert right / (right + missed) >= 0.95


@pytest.mark.parametrize(
    "unit",
    [
        "c2c ",
        "No C2C, W2 or 1099 ",
        "corp to corp w2 only ",
        "w2's not c2c ",
        "c2c no ",
        "not only w2 ",
    ],
)
def test_co_tax_01_many_mentions_are_read_in_linear_time(unit: str) -> None:
    """Every mention once looked at its whole clause: 16k characters of "c2c " took 9 s."""
    text = (unit * (MAX_TEXT // len(unit)))[:MAX_TEXT]
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    to_facts(RawJob(source_job_id="j", url="https://example.com/j", title="Engineer", text=text))
    assert time.process_time() - started < 2.0

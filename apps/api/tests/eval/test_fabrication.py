"""NFR-11 gate: at least 1,000 invented facts per code check, and none gets through, so the rate
is below 0.3% with 95% confidence (rule of three). See tests/eval/fabrication.py."""

import json
import os

import pytest

from tests.eval.fabrication import (
    GATES,
    HOLES_FILE,
    LEFT_TO_AI,
    blind,
    escaped,
    generated,
    measure,
)

GENERATED = measure(generated())


@pytest.mark.parametrize("gate", list(GATES))
def test_nfr_11_no_invented_fact_gets_past_the_code_check(gate: str) -> None:
    result = GENERATED[gate]
    assert result["fabricated"] >= 1000
    assert result["escaped"] == 0, result["by_kind"]


def test_nfr_11_the_environment_line_lists_only_tools_its_line_names() -> None:
    env = GENERATED["environment"]
    assert env["claims"] >= 300
    assert env["unsupported"] == 0


def test_nfr_11_faithful_rewrites_still_get_through() -> None:
    # A gate that refuses everything would pass the tests above.
    assert GENERATED["tailor"]["faithful_kept"] == GENERATED["tailor"]["faithful"]
    assert GENERATED["letter"]["faithful_kept"] >= GENERATED["letter"]["faithful"] // 2


def test_nfr_11_left_to_ai_kinds_are_the_ones_the_code_check_lets_through() -> None:
    """Holds the honest limit in view: these invented facts pass the code check today; when one
    stops passing, move it out of LEFT_TO_AI so the gate counts it."""
    for gate in GATES:
        for kind in LEFT_TO_AI:
            escaped, tried = GENERATED[gate]["by_kind"][kind]
            assert escaped > 0, (gate, kind, tried)


def test_nfr_11_the_ai_path() -> None:
    # The environment only: Settings() would read the real .env file.
    if not os.environ.get("CAREEROS_ANTHROPIC_API_KEY"):
        pytest.skip("no AI key: the AI draft and the AI check are not measured (NFR-11)")
    pytest.skip(
        "not measured yet: add the AI draft + check pipeline to fabrication.GATES, then run"
        " `make fabrication` (NFR-11)"
    )


BLIND = blind()


def test_nfr_11_the_blind_set_has_600_invented_claims_written_without_the_code() -> None:
    claims = [c for case in BLIND for c in case["claims"]]
    assert len(BLIND) == 50
    assert len(claims) == 1000
    assert sum(c["fabricated"] for c in claims) == 600


@pytest.mark.parametrize("gate", list(GATES))
def test_nfr_11_on_the_blind_set_only_the_known_holes_get_through(gate: str) -> None:
    """Every invented claim that gets through is written down in blind_holes.json: all are a
    lowercase skill or title (left to the AI check). A new one fails here: fix the gate. One that
    no longer gets through fails too: take it out of the file."""
    holes = json.loads(HOLES_FILE.read_text())[gate]
    assert escaped(BLIND, gate) == holes
    assert {kind for _, _, kind in holes} <= {
        "tool_lowercase",
        "new_title_or_seniority",
        "tool_from_other_job",  # "pytest", a lowercase tool from another job
    }


def test_nfr_11_faithful_blind_claims_still_get_through() -> None:
    result = measure(BLIND)
    assert result["tailor"]["faithful_kept"] >= 390
    assert result["letter"]["faithful_kept"] >= 200
    assert result["environment"]["unsupported"] == 0

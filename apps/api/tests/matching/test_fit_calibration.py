"""The calibration report (CO-EVAL-05) is generated from sets 1 and 2 and kept up to date."""

from tests.matching.fit_calibration import REPORT, calibration_error, render


def test_co_eval_05_the_report_is_up_to_date() -> None:
    assert REPORT.read_text() == render(), "out of date: run `make fit-calibration`"


def test_co_eval_05_the_report_covers_both_sets_and_never_set_3() -> None:
    text = render()
    assert "## Set 1" in text
    assert "## Set 2" in text
    assert "Expected calibration error" in text
    assert "fit_gold_3" not in text


def test_co_eval_05_calibration_error_is_the_weighted_gap_per_bucket() -> None:
    rows = [
        {"id": "a", "want": "good", "got": "good", "score": 90},
        {"id": "b", "want": "low", "got": "low", "score": 10},
    ]
    assert calibration_error(rows) == 0.1  # 0.5 x |0.9 - 1| + 0.5 x |0.1 - 0|

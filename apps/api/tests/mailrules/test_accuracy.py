"""Measured mail accuracy on labelled sets of made-up mail, and the gate: a category moves an
application on its own only when, on the third set written without reading the rules (sets 1 and
2 shaped the rules, so they are reports only), the Wilson 95% lower bound of "named right / named"
reaches 0.97 for rejection and interview (the book's number) and 0.80 for receipt and offer, both
with and without the three exposed items (the stricter counts)."""

import json
from collections import Counter
from pathlib import Path
from typing import Any, get_args

import pytest

from careeros_api.mail import service, signals
from careeros_api.mail.signals import moves_on_its_own
from careeros_api.mailrules import Message
from tests.mailrules.accuracy import (
    BLIND3_FILE,
    EXPOSED,
    LABELLED,
    TUNED_FILE,
    gate_result,
    measure,
)


def _results(**precision: tuple[int, int]) -> dict[str, Any]:
    """A results file where each named category was right `caught` of `called` times."""
    return {
        "mails": 300,
        "categories": {
            c: {"mails": 30, "caught": caught, "called": called, "unsure": 0}
            for c, (caught, called) in precision.items()
        },
    }


def test_co_mail_15_the_set_has_300_mails_with_30_of_each_category() -> None:
    counts = Counter(case["want"] for case in LABELLED)
    assert len(LABELLED) >= 300
    assert set(counts) == set(get_args(signals.MailCategory))
    assert min(counts.values()) >= 30, counts
    assert len({case["name"] for case in LABELLED}) == len(LABELLED)


def test_co_mail_15_rejection_and_interview_are_right_at_least_97_percent() -> None:
    rows = measure()["categories"]
    for category, row in rows.items():
        print(category, row)  # noqa: T201
    for category in ("rejection", "interview"):
        row = rows[category]
        assert row["called"], category
        assert row["caught"] / row["called"] >= 0.97, (category, row)


def test_co_mail_15_the_results_file_matches_the_labelled_set() -> None:
    written = json.loads(TUNED_FILE.read_text())
    assert written == measure(), "out of date: run `make mail-accuracy`"


@pytest.mark.parametrize(
    ("right", "named", "bound"),
    [(12, 12, 0.757), (15, 15, 0.796), (14, 15, 0.702), (13, 14, 0.685), (0, 0, 0.0)],
)
def test_co_mail_15_the_lower_bound_is_wilsons_95_percent(
    right: int, named: int, bound: float
) -> None:
    assert round(signals.lower_bound(right, named), 3) == bound


def test_co_mail_15_the_gate_reads_only_the_third_blind_set() -> None:
    # Sets 1 and 2 shaped the rules (their misses were fixed), so they are reports only.
    assert signals.ACCURACY_FILE.name == "mail_accuracy_gate.json"
    source = Path(signals.__file__).read_text()
    assert "mail_accuracy.json" not in source
    assert "mail_accuracy_unseen" not in source
    assert signals.load_accuracy(signals.ACCURACY_FILE) == signals.ACCURACY


def test_co_mail_15_the_gate_file_comes_only_from_the_third_blind_set() -> None:
    if not BLIND3_FILE.exists():
        assert not signals.ACCURACY_FILE.exists(), "no third blind set yet: no gate file"
        return
    blind3 = json.loads(BLIND3_FILE.read_text())
    written = json.loads(signals.ACCURACY_FILE.read_text())
    assert written == gate_result(blind3), "out of date: run `make mail-accuracy-gate`"
    assert written["without_exposed"]["mails"] == written["mails"] - len(EXPOSED)


@pytest.mark.parametrize("content", [None, "", "\n", json.dumps(measure([]))])
def test_co_mail_15_no_gate_file_or_an_empty_set_moves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str | None
) -> None:
    gate = tmp_path / "mail_accuracy_gate.json"
    if content is not None:
        gate.write_text(content)
    monkeypatch.setattr(signals, "ACCURACY", signals.load_accuracy(gate))

    for category in signals.SURE_MOVES:
        assert not signals.tested_sure(category)
        assert moves_on_its_own("saved", category) is None
    shown = service.accuracy()
    assert shown.mails == 0
    assert [row.category for row in shown.categories] == list(signals.SURE_BOUND)
    assert not any(row.moves_on_its_own for row in shown.categories)


def test_co_mail_15_the_needed_bounds_are_the_books() -> None:
    assert signals.SURE_BOUND == {
        "confirmation": 0.80,
        "interview": 0.97,
        "offer": 0.80,
        "rejection": 0.97,
    }


def test_co_mail_15_a_category_under_its_bound_never_moves_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        signals, "ACCURACY", _results(interview=(120, 120), offer=(19, 19), rejection=(130, 130))
    )

    assert moves_on_its_own("screening", "interview") is None  # 0.969 < 0.97
    assert moves_on_its_own("applied", "offer") == "offer"  # 0.832 is enough for 0.80
    assert moves_on_its_own("applied", "rejection") == "rejected"  # 0.971
    assert not signals.tested_sure("confirmation")  # a category the file does not name


def test_co_mail_15_at_97_percent_interview_moves_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(interview=(130, 130)))
    assert moves_on_its_own("screening", "interview") == "interview"
    monkeypatch.setattr(signals, "ACCURACY", _results(interview=(100, 100)))  # 0.963
    assert moves_on_its_own("screening", "interview") is None


def test_co_mail_15_too_few_named_mails_prove_nothing_even_when_all_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(confirmation=(5, 5), offer=(0, 0)))

    assert moves_on_its_own("saved", "confirmation") is None
    assert moves_on_its_own("applied", "offer") is None


def test_co_mail_15_the_stricter_of_with_and_without_the_exposed_items_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passes, fails = _results(rejection=(130, 130)), _results(rejection=(100, 101))
    monkeypatch.setattr(signals, "ACCURACY", passes | {"without_exposed": fails})
    assert not signals.tested_sure("rejection")
    assert moves_on_its_own("applied", "rejection") is None
    monkeypatch.setattr(signals, "ACCURACY", fails | {"without_exposed": passes})
    assert not signals.tested_sure("rejection")
    monkeypatch.setattr(signals, "ACCURACY", passes | {"without_exposed": passes})
    assert signals.tested_sure("rejection")


def test_co_mail_15_the_exposed_items_are_named_and_left_out_of_the_second_result() -> None:
    assert {"b3-otp-16", "b3-otp-17", "b3-unk-15"} == EXPOSED
    cases = [
        {"name": "x-1", "want": "rejection", "subject": "", "text": "We will not move forward."},
        {"name": "b3-otp-16", "want": "otp", "subject": "", "text": "Your code is 123456"},
    ]
    both = gate_result(cases)
    assert both["mails"] == 2
    assert both["without_exposed"]["mails"] == 1


def test_co_mail_15_the_status_says_per_category_what_was_caught_and_what_may_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    results = _results(
        confirmation=(30, 30), interview=(130, 130), offer=(29, 31), rejection=(30, 30)
    )
    monkeypatch.setattr(signals, "ACCURACY", results)

    shown = service.accuracy()

    assert shown.mails == 300
    offer = next(row for row in shown.categories if row.category == "offer")
    assert (offer.mails, offer.caught, offer.wrong, offer.moves_on_its_own) == (30, 29, 2, False)
    assert [row.category for row in shown.categories if row.moves_on_its_own] == [
        "confirmation",
        "interview",
    ]
    rejection = next(row for row in shown.categories if row.category == "rejection")
    assert (rejection.needed, rejection.lower_bound) == (0.97, 0.886)  # 30 of 30 proves 88.6%
    # the stricter result is the one shown
    monkeypatch.setattr(
        signals, "ACCURACY", results | {"without_exposed": _results(interview=(20, 20))}
    )
    interview = next(row for row in service.accuracy().categories if row.category == "interview")
    assert (interview.caught, interview.wrong, interview.moves_on_its_own) == (20, 0, False)


def test_co_mail_15_a_mailing_keeps_its_category_but_never_moves_on_its_own() -> None:
    bulk = Message(
        sender="Talent <no-reply@ats.example>",
        subject="Update",
        text="We have decided to move forward with other candidates. Unsubscribe",
        automatic=True,
    )
    receipt = Message(
        sender="Juniper Transit <no-reply@us.greenhouse-mail.io>",
        subject="Thank you for applying",
        text="Thank you for applying to the Data Engineer role.",
        automatic=True,
    )

    assert (signals.read(bulk).category, signals.read(bulk).mailing) == ("rejection", True)
    assert (signals.read(receipt).category, signals.read(receipt).mailing) == (
        "confirmation",
        False,
    )

"""Measured mail accuracy on labelled sets of made-up mail, and the gate: a category moves an
application on its own only when, on the set written without reading the rules, the Wilson 95%
lower bound of "named right / named" reaches 0.90 for rejection and 0.80 for receipt, interview
and offer."""

import json
from collections import Counter
from typing import Any, get_args

import pytest

from careeros_api.mail import service, signals
from careeros_api.mail.signals import moves_on_its_own
from careeros_api.mailrules import Message
from tests.mailrules.accuracy import LABELLED, TUNED_FILE, measure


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


def test_co_mail_15_the_gate_reads_the_blind_set_not_the_tuned_one() -> None:
    assert signals.ACCURACY_FILE.name == "mail_accuracy_unseen.json"
    assert json.loads(signals.ACCURACY_FILE.read_text()) == signals.ACCURACY


def test_co_mail_15_a_category_under_its_bound_never_moves_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(interview=(15, 15), offer=(19, 19)))

    assert moves_on_its_own("screening", "interview") is None  # 0.796 < 0.80
    assert moves_on_its_own("applied", "offer") == "offer"  # 0.832
    assert not signals.tested_sure("confirmation")  # a category the file does not name


def test_co_mail_15_too_few_named_mails_prove_nothing_even_when_all_right(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(confirmation=(5, 5), offer=(0, 0)))

    assert moves_on_its_own("saved", "confirmation") is None
    assert moves_on_its_own("applied", "offer") is None


def test_co_mail_15_rejection_needs_a_bound_of_90_percent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(rejection=(19, 19), interview=(19, 19)))
    assert moves_on_its_own("applied", "rejection") is None  # 0.832: enough for an interview
    assert moves_on_its_own("screening", "interview") == "interview"

    monkeypatch.setattr(signals, "ACCURACY", _results(rejection=(35, 35)))
    assert moves_on_its_own("applied", "rejection") == "rejected"  # 0.901


def test_co_mail_15_the_status_says_per_category_what_was_caught_and_what_may_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    results = _results(
        confirmation=(30, 30), interview=(29, 29), offer=(29, 31), rejection=(30, 30)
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

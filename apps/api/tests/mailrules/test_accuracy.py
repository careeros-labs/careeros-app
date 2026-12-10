"""Measured mail accuracy on a labelled set of made-up mail, and the gate it sets: a category
moves an application on its own only when the rules were right at least 97% of the times they
named it."""

import json
from collections import Counter
from typing import Any, get_args

import pytest

from careeros_api.mail import service, signals
from careeros_api.mail.signals import moves_on_its_own
from careeros_api.mailrules import Message
from tests.mailrules.accuracy import LABELLED, measure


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
        assert row["caught"] / row["called"] >= signals.SURE_PRECISION, (category, row)


def test_co_mail_15_the_results_file_matches_the_labelled_set() -> None:
    written = json.loads(signals.ACCURACY_FILE.read_text())
    assert written == measure(), "out of date: run `make mail-accuracy`"


def test_co_mail_15_a_category_under_97_percent_never_moves_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(rejection=(96, 100), interview=(30, 30)))

    assert moves_on_its_own("applied", "rejection") is None
    assert moves_on_its_own("screening", "interview") == "interview"
    assert not signals.tested_sure("offer")  # a category the file does not name never moves


def test_co_mail_15_a_category_never_named_on_the_test_mail_is_not_sure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", _results(confirmation=(0, 0)))

    assert moves_on_its_own("saved", "confirmation") is None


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
        "rejection",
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

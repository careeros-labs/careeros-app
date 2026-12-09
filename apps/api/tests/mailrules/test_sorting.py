"""Sorting job mail by rules: each label says why and quotes the words that decided it."""

from collections import Counter
from typing import Any, get_args

import pytest

from careeros_api.mailrules import Category, Message, classify, visible_text, worth_reading
from tests.mailrules.cases import CASES, message, named

SORTING = CASES["sorting"]


def _shown(m: Message) -> str:
    return " ".join(f"{m.subject}\n{visible_text(m)}".split())


@named(SORTING)
def test_e2_each_fixture_mail_gets_its_label_with_a_reason(case: dict[str, Any]) -> None:
    m = message(case)
    found = classify(m)
    assert found.category == case["want"], found
    assert found.reason
    if found.evidence is not None:
        assert found.evidence.where in {"subject", "body", "sender", "header"}
        assert found.evidence.quote
        if found.evidence.where in {"subject", "body"}:
            assert found.evidence.quote in _shown(m)


def test_e2_the_fixture_set_covers_every_label() -> None:
    assert {c["want"] for c in SORTING} == set(get_args(Category))
    assert min(Counter(c["want"] for c in SORTING).values()) >= 5


def test_e2_precision_per_label_is_at_least_95_percent() -> None:
    predicted = Counter[str]()
    correct = Counter[str]()
    for case in SORTING:
        got = classify(message(case)).category
        predicted[got] += 1
        correct[got] += got == case["want"]
    precision = {label: correct[label] / predicted[label] for label in predicted}
    print(f"precision per label on {len(SORTING)} mails: {precision}")  # noqa: T201
    assert all(p >= 0.95 for p in precision.values()), precision


def test_e2_quoted_history_does_not_decide_the_label() -> None:
    m = Message(
        sender="Sam <sam@harborline.example>",
        subject="Re: Data Engineer",
        text="Thanks, I will check with the hiring team.\n"
        "On Mon, Dec 7, 2026 Ravi wrote:\n> We are pleased to extend an offer",
    )
    assert classify(m).category == "recruiter_outreach"


def test_e2_long_numbers_never_appear_in_a_quote() -> None:
    m = Message(
        sender="Raj <raj@techsmart.example>",
        subject="Java Developer",
        text="End client: Example Bank, account 123456789012. Duration: 6 months.",
    )
    found = classify(m)
    assert found.category == "vendor_requirement"
    assert found.evidence is not None
    assert "123456789012" not in found.evidence.quote


@pytest.mark.parametrize(
    ("sender", "subject"),
    [
        ("Juniper Transit <no-reply@us.greenhouse-mail.io>", "Thank you for applying"),
        ("Prairie Systems <careers@prairie.icims.com>", "Prairie Systems"),
        ("Lee <lee@juniper.example>", "Interview invitation"),
        ("Priya <priya@quickhire.example>", "Data Engineer opportunity"),
        ("Bank <no-reply@examplebank.example>", "Update on your application"),
    ],
)
def test_e2_first_look_reads_mail_whose_header_looks_like_job_mail(
    sender: str, subject: str
) -> None:
    assert worth_reading(sender, subject)


@pytest.mark.parametrize(
    ("sender", "subject"),
    [
        ("Mom <mom@family.example>", "Dinner on Sunday?"),
        ("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Undeliverable"),
        ("Lee <lee@juniper.example>", "Automatic reply: out of office"),
        ("Example Bank <alerts@examplebank.example>", "Your statement is ready"),
    ],
)
def test_e2_first_look_skips_mail_whose_header_says_nothing_of_a_job(
    sender: str, subject: str
) -> None:
    assert not worth_reading(sender, subject)

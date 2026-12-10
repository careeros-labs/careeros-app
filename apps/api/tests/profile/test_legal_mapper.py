"""The legal mapper (CO-ANS-02, CO-LEGAL-01): the saved work status and the form's real options give
one true option or nothing (the person answers). Code only, no AI; a citizenship claim only ever
comes from the status "citizen"."""

from typing import Any

import pytest

from careeros_api.profile import answers, legal
from careeros_api.profile.schemas import FormQuestion

STATUSES = ["citizen", "green_card", "h1b", "opt", "stem_opt", "h4_ead", "other"]


def ask(text: str, options: list[str], field_type: Any = "select") -> FormQuestion:
    return FormQuestion(text=text, field_type=field_type, options=options)


STATUS_3 = ask(
    "What is your citizenship or residency status?",
    [
        "U.S. Citizen/Permanent Resident",
        "Non-citizen allowed to work for any employer",
        "Non-citizen seeking work authorization",
    ],
)
CITIZENSHIP = ask(
    "Citizenship status", ["U.S. Citizen", "Non-citizen allowed to work for any employer", "No"]
)
SPONSOR_3 = ask(
    "Will you now or in the future require visa sponsorship to work at Northwind?",
    [
        "Yes, I will require sponsorship now",
        "Yes, I will require sponsorship in the future",
        "No, I do not and will not require sponsorship",
    ],
)
AUTH_3 = ask(
    "Are you legally authorized to work in the United States without sponsorship?",
    [
        "Yes, no restriction.",
        "Yes, but I will need sponsorship in the future.",
        "No, I need sponsorship now.",
    ],
)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        (
            STATUS_3,
            {
                "citizen": "U.S. Citizen/Permanent Resident",
                "green_card": "U.S. Citizen/Permanent Resident",
            },
        ),
        (
            CITIZENSHIP,
            {
                "citizen": "U.S. Citizen",
                "green_card": "Non-citizen allowed to work for any employer",
            },
        ),
        (
            SPONSOR_3,
            {
                "citizen": "No, I do not and will not require sponsorship",
                "green_card": "No, I do not and will not require sponsorship",
                "h1b": "Yes, I will require sponsorship now",
                "opt": "Yes, I will require sponsorship in the future",
                "stem_opt": "Yes, I will require sponsorship in the future",
            },
        ),
        (
            AUTH_3,
            {
                "citizen": "Yes, no restriction.",
                "green_card": "Yes, no restriction.",
                "h1b": "No, I need sponsorship now.",
                "opt": "Yes, but I will need sponsorship in the future.",
                "stem_opt": "Yes, but I will need sponsorship in the future.",
            },
        ),
        # No option is true for a green card holder or a citizen: never the first option.
        (
            ask("Will you now or in the future require sponsorship?", ["Yes, now", "Yes, later"]),
            {"h1b": "Yes, now", "opt": "Yes, later", "stem_opt": "Yes, later"},
        ),
    ],
    ids=["status-3", "citizenship", "sponsor-3", "auth-3", "no-true-option"],
)
def test_co_ans_02_each_status_gets_its_one_true_option_or_none(
    question: FormQuestion, expected: dict[str, str]
) -> None:
    got = {status: legal.answer(question, status) for status in STATUSES}
    assert got == {status: expected.get(status) for status in STATUSES}


@pytest.mark.parametrize(
    ("text", "answers_by_status"),
    [
        (
            "Are you a U.S. citizen?",
            {"citizen": "Yes", "green_card": "No", "h1b": "No", "opt": "No", "stem_opt": "No"}
            | {"h4_ead": "No"},
        ),
        (
            "Are you legally authorized to work in the United States?",
            {"citizen": "Yes", "green_card": "Yes", "h1b": "Yes", "opt": "Yes", "stem_opt": "Yes"}
            | {"h4_ead": "Yes"},
        ),
        (
            "Will you now or in the future require sponsorship for employment visa status?",
            {"citizen": "No", "green_card": "No", "h1b": "Yes", "opt": "Yes", "stem_opt": "Yes"},
        ),
        (
            "Do you require sponsorship?",
            {"citizen": "No", "green_card": "No", "h1b": "Yes", "opt": "No", "stem_opt": "No"}
            | {"h4_ead": "No"},
        ),
        (
            "Will you require sponsorship in the future?",
            {"citizen": "No", "green_card": "No", "h1b": "Yes", "opt": "Yes", "stem_opt": "Yes"},
        ),
        # Another country, or an employer-tied question: always the person's.
        ("Are you legally entitled to work in Canada?", {}),
        ("Are you legally authorized to work in the United States for our Company?", {}),
    ],
)
def test_co_ans_02_yes_no_questions_follow_the_status(
    text: str, answers_by_status: dict[str, str]
) -> None:
    question = ask(text, ["Yes", "No"])
    got = {status: legal.answer(question, status) for status in STATUSES}
    assert got == {status: answers_by_status.get(status) for status in STATUSES}


def test_co_legal_01_a_typed_citizenship_status_is_the_true_fixed_text() -> None:
    question = ask("What is your citizenship status?", [], "text")
    assert legal.answer(question, "citizen") == "US citizen"
    assert legal.answer(question, "green_card") == (
        "Lawful permanent resident; authorized to work for any US employer"
    )
    assert legal.answer(question, "other") is None
    assert legal.answer(question, None) is None


CITIZEN_QUESTIONS = [
    "Are you a U.S. citizen?",
    "Are you a US citizen?",
    "Are you a citizen of the United States?",
    "Citizenship status",
    "What is your citizenship status?",
    "What is your citizenship or residency status?",
    "U.S. citizenship",
    "Are you a United States citizen or national?",
]
CITIZEN_OPTIONS = [
    ["Yes", "No"],
    ["U.S. Citizen", "Non-citizen", "No"],
    ["US Citizen", "Permanent Resident", "Other"],
    ["Citizen", "Non-citizen allowed to work for any employer"],
    ["I am a U.S. citizen", "I am not a U.S. citizen"],
    ["Yes, I am a US citizen", "No"],
    [],
]


@pytest.mark.parametrize("status", [s for s in STATUSES if s != "citizen"] + [None])
def test_co_legal_01_no_status_but_citizen_can_ever_claim_citizenship(status: str | None) -> None:
    for text in CITIZEN_QUESTIONS:
        for options in CITIZEN_OPTIONS:
            question = ask(text, options, "select" if options else "text")
            value = legal.answer(question, status)
            if value is None:
                continue
            words = answers.clean(value)
            claims = "citizen" in words.split() and not ({"non", "not"} & set(words.split()))
            assert not claims, (status, text, options, value)
            if answers.classify(text) == "us_citizen":
                assert words != "yes", (status, text, value)


def test_co_ans_04_a_legal_checkbox_is_never_answered() -> None:
    box = ask("Authorized to work in the United States", ["Yes"], "checkbox")
    assert [legal.answer(box, status) for status in STATUSES] == [None] * len(STATUSES)

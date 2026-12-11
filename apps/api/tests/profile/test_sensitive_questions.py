"""Sensitive questions are never stored, never learned and never filled: the person answers them
each time. Sexual orientation, gender identity, pronouns, religion, age, marital status, pregnancy,
national origin. A learned answer must never reach one (it would get past always_decline)."""

import pytest

from careeros_api.profile import answers

SENSITIVE = [
    "Do you identify as LGBTQ+?",
    "Do you identify as lesbian, gay, bisexual or queer?",
    "What is your sexual orientation?",
    "Do you identify as transgender?",
    "What is your gender identity?",
    "What are your pronouns?",
    "Pronouns",  # was an unknown question, so learnable; now never stored or learned
    "What is your religion?",
    "What is your religious affiliation?",
    "How old are you?",
    "What is your age?",
    "What is your year of birth?",
    "What is your date of birth?",
    "What is your marital status?",
    "Are you pregnant or planning a pregnancy?",
    "What is your national origin?",
    "What is your nationality?",
    "What is your country of birth?",
    "What is your place of birth?",
]


@pytest.mark.parametrize("asked", SENSITIVE)
def test_a_sensitive_question_is_never_learned_or_filled(asked: str) -> None:
    assert answers.classify(asked) == "private_id", asked
    key, _, _ = answers.suggest(asked, "Example Bank")
    assert key is None, asked
    assert not answers.learnable(asked, "Example Bank"), asked


def test_the_18_or_older_question_stays_its_own_legal_question() -> None:
    assert answers.classify("Are you at least 18 years of age?") == "over_18"
    assert answers.classify("Are you 18 years or older?") == "over_18"

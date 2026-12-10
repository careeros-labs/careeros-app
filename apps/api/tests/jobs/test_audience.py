"""Who a posting welcomes, in its own words (CO-SRCH-02 chips New grad, OPT/CPT OK, Non-profit):
yes with the sentence as the quote, no when that sentence says not, unknown when nothing is said.
Made-up postings."""

from typing import Any

import pytest

from careeros_api.jobs.audience import audience


def read(text: str, title: str = "Software Engineer") -> dict[str, Any]:
    return {name: fact["value"] for name, fact in audience(title, text).items()}


@pytest.mark.parametrize(
    ("title", "text", "value"),
    [
        ("Software Engineer, New Grad", "Build things.", "yes"),
        ("Software Engineer", "Recent graduates are welcome to apply.", "yes"),
        ("Analyst", "Open to the class of 2027.", "yes"),
        ("Analyst", "For students graduating in May 2027.", "yes"),
        ("Engineer", "Our early career program starts in June.", "yes"),
        ("Engineer", "This is not a new grad role: 5 years needed.", "no"),
        # No new-grad role is named, so unknown (review 10 Dec: unknown beats a wrong yes).
        ("Engineer", "New grads are not eligible for this role.", "unknown"),
        ("Engineer", "5 years of Java.", "unknown"),
        ("Engineer", "Our founder is a graduate of Example University.", "unknown"),
    ],
)
def test_co_srch_02_new_grad_in_the_posting_s_words(title: str, text: str, value: str) -> None:
    assert read(text, title)["new_grad"] == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Visa: USC, GC, H4 EAD, OPT EAD.", "yes"),
        ("OPT and CPT candidates are welcome.", "yes"),
        ("Open to F-1 STEM OPT students.", "yes"),
        ("USC/GC only, no H1B, OPT or CPT.", "no"),
        ("We cannot accept OPT or CPT.", "no"),
        ("Candidates on OPT, CPT or H1B are not eligible.", "no"),
        ("You may opt in to our newsletter.", "unknown"),  # opt, not OPT
        ("Choose to opt for remote work.", "unknown"),
        ("Contract role.", "unknown"),
    ],
)
def test_co_srch_02_opt_cpt_in_the_posting_s_words(text: str, value: str) -> None:
    assert read(text)["opt_cpt"] == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("We are a nonprofit organization serving kids.", "yes"),
        ("Example Health is a not-for-profit health system.", "yes"),
        ("We are a 501(c)(3) charity.", "yes"),
        ("This role is H-1B cap-exempt.", "yes"),
        ("Experience working with nonprofits is a plus.", "unknown"),  # about clients
        ("We are not a nonprofit organization.", "no"),
        ("A software company.", "unknown"),
    ],
)
def test_co_srch_02_nonprofit_in_the_posting_s_words(text: str, value: str) -> None:
    assert read(text)["nonprofit"] == value


def test_co_srch_02_the_quote_is_the_posting_s_own_sentence() -> None:
    facts = audience("Engineer", "Remote team. OPT and CPT candidates are welcome. Apply now.")
    assert facts["opt_cpt"] == {
        "value": "yes",
        "quote": "OPT and CPT candidates are welcome.",
        "source": "rules",
        "confidence": 0.9,
    }
    assert audience("Engineer", "Nothing said.")["opt_cpt"] == {"value": "unknown"}


# Blind cases from review (10 Dec), written before the fix: a wrong yes is worse than unknown.
@pytest.mark.parametrize(
    "text",
    [
        "We cannot hire candidates who will need sponsorship now or later, including OPT.",
        "Only US citizens or green card holders; OPT EAD holders will not be considered.",
        "OPT and CPT candidates will not be sponsored.",
    ],
)
def test_co_srch_02_a_refusal_naming_opt_is_never_a_yes(text: str) -> None:
    assert read(text)["opt_cpt"] != "yes"


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("Staff Engineer", "You will mentor new grads. 8+ years of Java."),
        ("Senior Engineer", "We hire new graduates of our program as seniors after 8 years."),
        ("Senior Analyst", "College graduate with 7+ years of experience."),
        ("Director", "University graduate with 10 years in banking."),
        ("Engineer", "Recent graduates are welcome. 5+ years of Python required."),
    ],
)
def test_co_srch_02_senior_lines_that_name_graduates_are_not_new_grad(
    title: str, text: str
) -> None:
    assert read(text, title)["new_grad"] != "yes"


@pytest.mark.parametrize(
    "text",
    [
        "Experience at a nonprofit organization preferred.",
        "You will work with a 501(c)(3) client.",
    ],
)
def test_co_srch_02_nonprofit_experience_is_not_a_nonprofit_employer(text: str) -> None:
    assert read(text)["nonprofit"] != "yes"

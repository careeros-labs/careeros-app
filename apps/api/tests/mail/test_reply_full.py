"""The full reply to a vendor requirement: every claim comes from the mail or from what the person
confirmed; an empty fact stays a {placeholder}. Fictional data; nothing is stored or sent."""

import re
from decimal import Decimal

from careeros_api.mail.replies import FullFacts, SkillAsk, full_reply
from careeros_api.profile.schemas import RateFloor

MAIL = (
    "Role: Java Developer\nLocation: Austin, TX\nTax term: C2C\n"
    "Java required. Kafka required. Spark preferred."
)
C2C = RateFloor(tax_term="c2c", amount=Decimal("65"), currency="USD", period="hour")
W2 = RateFloor(tax_term="w2", amount=Decimal("55"), currency="USD", period="hour")


def facts(**changes: object) -> FullFacts:
    base: dict[str, object] = {
        "mail_text": MAIL,
        "title": "Java Developer",
        "location": "Austin, TX",
        "end_client": None,
        "duration": None,
        "vendor_name": "Arjun Rao",
        "terms": ("c2c",),
        "floors": (C2C, W2),
        "work_status": "Green card holder (US permanent resident)",
        "start_date": "4 January 2027",
        "skills": (
            SkillAsk("Java", "Java required.", "Order service rewrite"),
            SkillAsk("Kafka", "Kafka required.", None),
        ),
    }
    return FullFacts(**{**base, **changes})  # type: ignore[arg-type]


def test_the_subject_quotes_the_mails_title_and_city() -> None:
    assert full_reply(facts()).subject == "Re: Java Developer - Austin, TX"
    assert full_reply(facts(location=None)).subject == "Re: Java Developer"


def test_only_a_confirmed_skill_is_claimed_the_rest_is_a_gap() -> None:
    out = full_reply(facts())
    assert "Java" in out.text
    assert "Kafka" not in out.text
    assert out.gaps == ["Kafka"]
    assert {"fit_2", "fit_3"} <= set(out.placeholders)
    assert "fit_1" not in out.placeholders


def test_the_rate_is_the_floor_for_the_mails_tax_term_and_never_less() -> None:
    assert "Rate: $65/hr on C2C." in full_reply(facts()).text
    assert "Rate: $55/hr on W2." in full_reply(facts(terms=("w2",), mail_text="W2")).text
    assert "$" not in full_reply(facts(floors=())).text.split("Rate:")[1].split("\n")[0]


def test_a_yearly_or_unknown_floor_never_crashes() -> None:
    year = RateFloor(tax_term="full_time", amount=Decimal("150000"), currency="USD", period="year")
    assert (
        "Rate: $150,000 a year on full-time."
        in full_reply(facts(floors=(year,), terms=("full_time",))).text
    )
    odd = RateFloor(tax_term="w2", amount=Decimal("55"), currency="USD", period="unknown")
    out = full_reply(facts(floors=(odd,), terms=("w2",)))
    assert "Rate: $55 {rate_period} on W2." in out.text
    assert "rate_period" in out.placeholders


def test_no_saved_work_status_is_a_placeholder() -> None:
    out = full_reply(facts(work_status=None))
    assert "Work status: {work_status}." in out.text
    assert "work_status" in out.placeholders


def test_a_mail_with_no_term_invents_nothing() -> None:
    out = full_reply(facts(terms=(), start_date=None, vendor_name=None))
    assert "Rate: {rate} on {tax_term}." in out.text
    assert {"rate", "tax_term", "date", "vendor_first"} <= set(out.placeholders)
    assert set(re.findall(r"\{(\w+)\}", out.text)) == set(out.placeholders)


def test_every_filled_line_has_a_source() -> None:
    out = full_reply(facts())
    kinds = {s.source for s in out.sources}
    assert any("rate floor" in k for k in kinds)
    assert any("work" in k for k in kinds)
    assert all(s.line in out.text for s in out.sources)


def test_it_asks_only_for_what_the_mail_lacks() -> None:
    assert "Could you share the contract length?" in full_reply(facts()).text
    done = full_reply(facts(end_client="Example Bank", duration="12 months")).text
    assert "Could you share" not in done


CHAIN = "Who is the end client, and who is the prime vendor?"


def test_an_unknown_end_client_asks_the_chain_question_once() -> None:
    assert full_reply(facts()).text.count(CHAIN) == 1
    assert CHAIN not in full_reply(facts(end_client="Example Bank")).text

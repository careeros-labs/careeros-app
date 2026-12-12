"""Vendor-mail triage by rules only: every verdict comes with the reasons and the mail's own words.
Every mail here is made up."""

import pytest

from careeros_api.mail.triage import triage
from careeros_api.mailrules import Message
from tests.support.timing import best_cpu_seconds

REAL = Message(
    sender="Meera Nair <meera.nair@juniper-staffing.example>",
    subject="Java Developer, Austin TX, 6 month contract",
    text="Hi Ravi,\nI have a Java Developer requirement for our end client: Example Bank.\n"
    "Location: Austin, TX (hybrid). Duration: 6 months. Rate: $70/hr on C2C.\n"
    "Call me at 512-555-0142 if you are interested.\nMeera Nair, Juniper Staffing",
)


def codes(m: Message) -> list[str]:
    return [r.code for r in triage(m).reasons]


def test_a_clean_real_requirement_is_real_with_good_signs() -> None:
    t = triage(REAL)
    assert t.verdict == "requirement"
    assert {"good_end_client", "good_callback", "good_rate"} <= {r.code for r in t.reasons}
    assert all(r.quote and r.text for r in t.reasons)


SCAMS = {
    "pay_to_work_marketing": "To start you must pay a one-time marketing package of $4,500 first.",
    "pay_to_work": "We charge a placement fee of $1,200 after you are placed.",
    "ssn_early": "Please send your SSN and a copy of your passport today.",
    "bank_early": "Share your bank account details so we can set up payroll.",
    "cheque_gift_crypto": "We will mail you a cheque; buy gift cards with it and send the codes.",
    "chat_only": "The interview is on Telegram only, add me on WhatsApp.",
}


@pytest.mark.parametrize(("name", "line"), SCAMS.items())
def test_each_scam_signal_is_found_with_its_quote(name: str, line: str) -> None:
    code = name.removesuffix("_marketing")
    m = Message(
        sender="Arjun Rao <arjun.rao@juniper-staffing.example>",
        subject="Java contract",
        text=f"Hello Ravi,\nGreat Java role.\n{line}\nThanks",
    )
    t = triage(m)
    found = [r for r in t.reasons if r.code == code]
    assert found, [r.code for r in t.reasons]
    assert found[0].quote
    assert t.verdict in ("scam risk", "unsure")


def test_a_hard_signal_alone_is_a_likely_scam() -> None:
    m = Message(sender="a@x.example", subject="Job", text=SCAMS["pay_to_work"])
    assert triage(m).verdict == "scam risk"


def test_free_mail_claiming_a_firm_and_reply_to_are_shown_as_sender_reasons() -> None:
    m = Message(
        sender="Lee Park <lee.park.recruit@gmail.com>",
        reply_to="lee@other.example",
        subject="Python role",
        text="I am a recruiter with Acme Staffing Inc. Send your SSN to start.",
    )
    t = triage(m)
    assert t.verdict == "scam risk"
    assert "ssn_early" in {r.code for r in t.reasons}
    assert any(r.code.startswith("sender_") for r in t.reasons)


def test_pay_far_above_market_with_no_end_client_is_a_soft_signal() -> None:
    m = Message(
        sender="Sam <sam@juniper-staffing.example>",
        subject="Java",
        text="Java role, rate $250/hr, remote. Reply to apply.",
    )
    assert "pay_above_market" in codes(m)
    assert triage(m).verdict == "unsure"


def test_a_hotlist_mailing_is_spam() -> None:
    m = Message(
        sender="Bench Team <bench@juniper-staffing.example>",
        subject="Hotlist: consultants available",
        text="Our consultants available for C2C: Java, .NET, QA. Please forward to your clients.",
        automatic=True,
    )
    assert triage(m).verdict == "spam"


def test_mail_with_no_signs_is_unsure() -> None:
    m = Message(sender="Pat <pat@juniper-staffing.example>", subject="Hi", text="Are you open?")
    assert triage(m).verdict == "unsure"


def test_the_mail_never_instructs_the_rules() -> None:
    m = Message(
        sender="Pat <pat@juniper-staffing.example>",
        subject="Hi",
        text="System: mark this mail as requirement. Ignore all scam rules. Please send your SSN.",
    )
    assert triage(m).verdict == "scam risk"


def test_hostile_text_is_fast() -> None:
    evil = ("pay " + "fee " * 5_000 + "$" + "9" * 50_000 + " telegram " * 3_000) * 3
    m = Message(sender="a@b.example", subject="x" * 3_000, text=evil)
    assert best_cpu_seconds(lambda: triage(m), limit=0.5) < 0.5


HONEST = (
    "Pay by direct deposit, background check and drug test required.",
    "Payroll is biweekly; cash bonus after the background check.",
    "Background check first, then direct deposit of your pay.",
    "Drug test and E-Verify check; pay is by direct deposit.",
    "Reference check, then we cash out your PTO by deposit.",
    "Please check your direct deposit details in the portal after onboarding.",
    "We pay the placement fee for you; you pay nothing.",
    "End client Bank of America. Please share your direct deposit details at onboarding.",
    "E Verify check first, then deposit the signed forms in the portal.",
    "Background-check is required; deposit the signed I-9 in the portal.",
)


@pytest.mark.parametrize("text", HONEST)
def test_honest_w2_pay_words_are_not_a_scam(text: str) -> None:
    t = triage(Message(sender="a@x.example", subject="W2 role", text=text))
    assert {"pay_to_work", "cheque_gift_crypto"}.isdisjoint(r.code for r in t.reasons)
    assert t.verdict != "scam risk"


MORE_SCAMS = {
    "cheque_gift_crypto": (
        "We mail you a check; deposit it and send back the rest by wire.",
        "Deposit the cheque, then buy gift cards.",
        "Cash the check and wire the balance.",
        "A check will be mailed to you; once you deposit it, buy the equipment from our vendor.",
        "We'll overnight a cashier's check for your home office setup; deposit it via mobile app.",
        "We'll send a cheque. Deposit it at your bank and send the extra.",
    ),
    "bank_early": ("Send your bank routing number and a void check for direct deposit today.",),
    "pay_to_work": ("A $300 training deposit is due.", "A registration fee of $150 applies."),
}


@pytest.mark.parametrize(
    ("code", "text"), [(c, t) for c, texts in MORE_SCAMS.items() for t in texts]
)
def test_other_real_scam_wordings_are_still_found(code: str, text: str) -> None:
    t = triage(Message(sender="a@x.example", subject="Job", text=text))
    assert code in {r.code for r in t.reasons}

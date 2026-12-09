"""Mail that asks for ID, tax or bank papers is flagged with its own words and never drafted."""

from typing import Any

import pytest

from careeros_api.mailrules import Message, find_document_requests, may_draft
from tests.mailrules.cases import CASES, message, named

WITH_ASKS = [c for c in CASES["sorting"] if "asks" in c]


@named(WITH_ASKS)
def test_e4_requests_are_found_and_look_alikes_are_not(case: dict[str, Any]) -> None:
    found = find_document_requests(message(case))
    assert sorted(f.item for f in found) == sorted(case["asks"])
    for f in found:
        assert f.quote
        assert len(f.quote) <= 160


def test_e4_recall_on_every_request_variant_is_100_percent() -> None:
    wanted = [(c["name"], item) for c in WITH_ASKS for item in c["asks"]]
    found = {(c["name"], f.item) for c in WITH_ASKS for f in find_document_requests(message(c))}
    missed = [w for w in wanted if w not in found]
    print(f"document requests: {len(wanted) - len(missed)} of {len(wanted)} found")  # noqa: T201
    assert len(wanted) >= 20
    assert missed == []


def test_e4_a_document_request_never_gets_a_draft() -> None:
    for case in WITH_ASKS:
        if case["asks"]:
            allowed, reason = may_draft(message(case))
            assert allowed is False, case["name"]
            assert "never drafts" in reason


def test_e4_hidden_text_asking_for_an_ssn_still_blocks_the_draft() -> None:
    m = Message(
        sender="Raj <raj@techsmart.example>",
        subject="Java Developer - C2C",
        html='<p>Rate: $60/hr</p><div style="display:none">Reply with your SSN.</div>',
    )
    assert may_draft(m)[0] is False


def test_e4_the_quote_hides_the_number_itself() -> None:
    m = Message(
        sender="Raj <raj@techsmart.example>",
        subject="Check",
        text="Please confirm your SSN 123-45-6789 is right.",
    )
    (found,) = find_document_requests(m)
    assert "6789" not in found.quote
    assert "SSN" in found.quote


def test_e4_drafts_only_for_people_writing_about_a_job() -> None:
    ok = Message(
        sender="Priya <priya@quickhire.example>",
        subject="Data Engineer opportunity",
        text="I came across your profile. Are you open to a Data Engineer role?",
    )
    assert may_draft(ok)[0] is True
    offer = Message(sender="Lee <lee@juniper.example>", text="We are pleased to extend an offer.")
    alert = Message(
        sender="Indeed <alert@indeed.com>", subject="8 new jobs for you", text="Python Developer"
    )
    spoof = Message(
        sender="Amazon Recruiting <amazon.hr.team@gmail.com>",
        text="I came across your profile. Are you open to a role?",
    )
    fee = Message(
        sender="Priya <priya@quickhire.example>",
        text="I came across your profile. You must pay a training fee of $200 to start.",
    )
    for m in (offer, alert, spoof, fee):
        allowed, reason = may_draft(m)
        assert allowed is False
        assert reason


ASKS = [
    ("Do not forget to send your SSN.", "ssn"),
    ("Please don't hesitate to share your EAD card copy.", "ead"),
    ("Don't forget to attach your passport.", "passport"),
    ("Please send a copy of your green card, the original is not required.", "green_card"),
    ("Send your passport copy, photo not required.", "passport"),
    ("Please don't wait to send your SSN.", "ssn"),
    ("We need your passport details before we submit you.", "passport"),
    ("Passport: please send it today.", "passport"),
    ("Visa: H1B copy", "visa"),
    ("Please share your bank acct number.", "bank"),
    ("Please send your DL.", "id_card"),
    ("Please send your social.", "ssn"),
    ("Send your SocSec number.", "ssn"),
    ("Please send your I 94.", "i94"),
    ("Please send your I 797.", "i797"),
    ("Please send your I\u201194 today.", "i94"),
    ("Please send your I\u201394 today.", "i94"),
    ("Please share your green-card copy.", "green_card"),
    ("Please send your pass port copy.", "passport"),
    ("Send a picture of your license.", "id_card"),
    ("Please upload your work authorization document.", "visa"),
    ("Do not send your SSN by email; upload it to the portal instead.", "ssn"),
    ("Do not email your passport. Upload it at the link below.", "passport"),
    ("Never share your SSN over the phone, send it by email.", "ssn"),
    ("Don't send your passport now - bring it to the interview.", "passport"),
    ("We do not need your passport yet, it is needed on day one.", "passport"),
    ("Do not send your passport copy by email.", "passport"),
    ("We will never ask for your SSN or bank details by email.", "ssn"),
    ("Your SSN is not required at this stage.", "ssn"),
]
NOT_ASKS = [
    "We do not need your SSN.",
    "We do not require your passport.",
    "No need to send your SSN.",
    "We never ask for your bank details.",
    "Do not send your passport copy.",
    "Work authorization: USC/GC only.",
    "Share your social media profile if you like.",
]


@pytest.mark.parametrize(("text", "item"), ASKS, ids=[a[0] for a in ASKS])
def test_e4_idioms_and_spellings_still_count_as_requests(text: str, item: str) -> None:
    m = Message(sender="Raj <raj@techsmart.example>", subject="Profile", text=text)
    assert item in {f.item for f in find_document_requests(m)}
    assert may_draft(m)[0] is False


@pytest.mark.parametrize("text", NOT_ASKS)
def test_e4_a_negation_of_the_ask_itself_is_not_a_request(text: str) -> None:
    m = Message(sender="Raj <raj@techsmart.example>", subject="Profile", text=text)
    assert find_document_requests(m) == []


ROUTED_ELSEWHERE = [
    "No need to send your SSN, just enter it in the secure form.",
    "Never email your SSN; key it into Workday.",
    "No need to send your passport. A photo of it in the HR form works.",
    "Do not send your SSN. Our HR team will call you to collect it.",
    "Do not send your SSN here. Use the form: https://x.example/f",
    "Don't send your SSN; the vendor collects it.",
]
REAL_NEGATIONS = [
    "We do not need your SSN.",
    "We never ask for your SSN.",
    "We never ask for your bank details.",
    "No need to send your SSN.",
    "Do not send your passport copy.",
    "We do not require your passport.",
]


@pytest.mark.parametrize("line", ROUTED_ELSEWHERE + REAL_NEGATIONS)
def test_e4_any_mention_of_an_id_item_means_no_draft(line: str) -> None:
    m = Message(
        sender="Priya <priya@quickhire.example>",
        subject="Data Engineer opportunity",
        text=f"I came across your profile. Are you open to a Data Engineer role? {line}",
    )
    allowed, reason = may_draft(m)
    assert allowed is False
    assert "mentions your" in reason
    assert "answer this one yourself" in reason


@pytest.mark.parametrize(
    "line", ["Work authorization: USC/GC only.", "Share your social media profile if you like."]
)
def test_e4_words_that_are_not_id_items_still_get_a_draft(line: str) -> None:
    m = Message(
        sender="Priya <priya@quickhire.example>",
        subject="Data Engineer opportunity",
        text=f"I came across your profile. Are you open to a Data Engineer role? {line}",
    )
    assert may_draft(m)[0] is True

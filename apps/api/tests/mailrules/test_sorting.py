"""Sorting job mail by rules: each label says why and quotes the words that decided it."""

from collections import Counter
from typing import Any, get_args

import pytest

from careeros_api.mailrules import Category, Message, classify, visible_text, worth_reading
from tests.mailrules.cases import CASES, message, named
from tests.support.timing import best_cpu_seconds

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


@pytest.mark.parametrize(
    "subject",
    ["||" * 50_000, "Data Engineer || Denver, CO || " * 4_000, "A" * 100_000, "Aa, " * 25_000],
    ids=["pipes", "repeated", "capitals", "places"],
)
def test_e2_hostile_subjects_are_fast(subject: str) -> None:
    m = Message(sender="a@v.example", subject=subject, text="W2 contract", automatic=True)

    def read() -> None:
        classify(m)
        worth_reading(m.sender, subject)

    assert best_cpu_seconds(read, limit=0.5) < 0.5


def test_e2_a_vendor_subject_wins_over_interview_words_in_the_body() -> None:
    m = Message(
        sender="Kiran <kiran@peakvendor.example>",
        subject="Senior Java Developer - W2 Contract - 100% Remote",
        text="Interview: video interview, 2 rounds. Share your resume. Unsubscribe",
        automatic=True,
    )
    assert classify(m).category == "vendor_requirement"
    reply = Message(
        sender="Kiran <kiran@peakvendor.example>",
        subject="Re: Senior Java Developer - W2 Contract - 100% Remote",
        text="The client wants to schedule an interview for Thursday.",
    )
    assert classify(reply).category == "interview"


def test_e2_newsletters_without_a_job_signal_are_not_job_mail() -> None:
    masterclass = Message(
        sender="Code Academy <learn@codeacademy.example>",
        subject="Masterclass: system design for Senior Engineers",
        text="Save your seat. Are you open to learning new patterns? Unsubscribe",
        automatic=True,
    )
    digest = Message(
        sender="Tech Daily <newsletter@techdaily.example>",
        subject="Daily digest: top stories for engineers",
        text="Ten stories you may have missed. Unsubscribe",
        automatic=True,
    )
    for m in (masterclass, digest):
        found = classify(m)
        assert found.category == "unknown"
        assert found.reason == "A newsletter or advert, not job mail."


@pytest.mark.parametrize(
    ("sender", "subject", "text", "want"),
    [
        (
            "Tom Berg <tom@examplebank.example>",
            "Next steps: your offer and onboarding tips",
            "Hi Ravi, attached is your offer letter. Welcome aboard!",
            "offer",
        ),
        (
            "Dana Wells <dana@examplebank.example>",
            "Technical workshop interview - Example Bank",
            "Your interview is scheduled for Monday at 10 am.",
            "interview",
        ),
        (
            "Omar Hale <omar@lakeside-health.example>",
            "Interview tips before Thursday",
            "Your onsite interview is on Thursday at 2 pm. A few tips to prepare are below.",
            "interview",
        ),
        (
            "Example Bank Careers <events@examplebank.example>",
            "Hiring event: meet our data team",
            "We are hiring data engineers. Join us on Friday to meet the team.",
            "recruiter_outreach",
        ),
    ],
    ids=["offer with tips", "workshop interview", "interview tips", "events mailbox hiring"],
)
def test_e2_job_mail_with_marketing_words_keeps_its_category(
    sender: str, subject: str, text: str, want: str
) -> None:
    assert classify(Message(sender=sender, subject=subject, text=text)).category == want


@pytest.mark.parametrize(
    ("subject", "text", "want"),
    [
        (
            "Your interview on Wednesday",
            "We regret to inform you that the hiring manager is out sick, so we need to"
            " reschedule your interview to Thursday.",
            "interview",
        ),
        (
            "Interview shift",
            "You were not selected for the night shift, so your interview is on the day team."
            " Your interview is confirmed for Monday at 10 am.",
            "interview",
        ),
        (
            "Senior Java Developer - Dallas",
            "We have a contract offer for a Senior Java Developer in Dallas, TX. C2C, 12 months.",
            "vendor_requirement",
        ),
        (
            "Data Engineer role",
            "Could you take a look at this task list for the Data Engineer role and send me"
            " your availability for a call?",
            "interview",
        ),
        (
            "New on our blog",
            "Read our new case study on scaling data pipelines.",
            "unknown",
        ),
        (
            "Your application",
            "Should you apply again in future we would be glad to hear from you, but we have"
            " decided to move forward with other candidates.",
            "rejection",
        ),
        (
            "Your application",
            "Thank you for your time at the final interview last week. Unfortunately, we have"
            " decided not to move forward with your application.",
            "rejection",
        ),
        (
            "Your application",
            "Thanks for meeting the team for the onsite interview. After careful thought, we"
            " have decided to move forward with other candidates.",
            "rejection",
        ),
        (
            "Your application",
            "Thank you for taking the time for the phone interview. We regret to inform you that"
            " we will not be proceeding with your application.",
            "rejection",
        ),
        (
            "Your application",
            "We have reviewed your case study and decided not to invite you to the next"
            " interview round.",
            "rejection",
        ),
    ],
    ids=[
        "regret then reschedule",
        "not selected for a shift",
        "vendor contract offer",
        "task list and a call",
        "blog case study",
        "should then a rejection",
        "after the final interview",
        "after the onsite interview",
        "after the phone interview",
        "not invited to the next stage",
    ],
)
def test_e2_ordinary_mail_with_loose_words_keeps_its_category(
    subject: str, text: str, want: str
) -> None:
    m = Message(sender="Lee <lee@juniper.example>", subject=subject, text=text)
    assert classify(m).category == want

"""Which application a job mail is about, by rules only; every mail is made up."""

from typing import Any
from uuid import uuid7

import pytest

from careeros_api.mail import signals
from careeros_api.mail.signals import (
    CATEGORY,
    SURE_MOVES,
    Candidate,
    known_sender,
    matching,
    moves_on_its_own,
    stage_to_suggest,
)
from careeros_api.mailrules import Message

# The stage rules here assume each sure category has enough proof on the blind test mail; the
# gate itself is tested in tests/mailrules/test_accuracy.py.
PROVEN: dict[str, Any] = {
    "mails": 400,
    "categories": {
        c: {"mails": 100, "caught": 100, "called": 100, "unsure": 0} for c in SURE_MOVES
    },
}
JAVA = Candidate(uuid7(), "Senior Java Developer", "Juniper Transit Inc.", None, ())
DATA = Candidate(uuid7(), "Data Engineer", "Juniper Transit", None, ())
VENDOR = Candidate(uuid7(), "Java Developer", None, None, ("arjun.rao@gmail.com",))
DOMAIN = Candidate(uuid7(), "QA Lead", "Harbor", "careers.harborline.example", ())


def test_e3_company_name_and_every_title_word_must_both_be_in_the_mail() -> None:
    about_java = Message(
        "Juniper Transit <no-reply@hire.lever.co>",
        "Your application",
        "Thanks for applying to the Java Developer role at Juniper Transit.",
    )
    title_only = Message("Lee <lee@other.example>", "Java Developer", "Java Developer role.")

    assert matching([JAVA, DATA], about_java) == [JAVA.application_id]  # "Senior" is filler
    assert matching([JAVA, DATA], title_only) == []


def test_e3_a_vendor_who_mailed_the_job_counts_by_address_not_by_free_mail_domain() -> None:
    same = Message("Arjun <arjun.rao@gmail.com>", "Re: Java Developer", "Client said no.")
    stranger = Message("Sam <sam@gmail.com>", "Java Developer", "Client said no.")

    assert matching([VENDOR], same) == [VENDOR.application_id]
    assert matching([VENDOR], stranger) == []


def test_e3_the_company_domain_counts_for_its_subdomains() -> None:
    mail = Message("Lee <lee@mail.harborline.example>", "QA Lead", "About the QA Lead role.")

    assert matching([DOMAIN], mail) == [DOMAIN.application_id]


def test_e2_known_sender_is_the_address_or_its_company_never_a_free_mail_service() -> None:
    known = {"priya@quickhire.example", "arjun.rao@gmail.com"}

    assert known_sender("sam@quickhire.example", known)
    assert known_sender("arjun.rao@gmail.com", known)
    assert not known_sender("someone@gmail.com", known)
    assert not known_sender("", known)


def test_e2_rule_names_map_onto_the_product_categories_ending_in_unknown() -> None:
    assert CATEGORY["vendor_requirement"] == "recruiter_outreach"
    assert CATEGORY["document_request"] == "info_request"
    assert CATEGORY["job_alert"] == CATEGORY["unknown"] == "unknown"


def test_co_trk_07_only_a_forward_move_from_an_open_stage_happens_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", PROVEN)
    assert moves_on_its_own("saved", "confirmation") == "applied"
    assert moves_on_its_own("applied", "confirmation") is None  # only from saved
    assert moves_on_its_own("screening", "interview") == "interview"
    assert moves_on_its_own("offer", "interview") is None  # never backwards
    assert moves_on_its_own("negotiating", "offer") is None
    assert moves_on_its_own("assessment", "rejection") == "rejected"
    assert moves_on_its_own("interview", "rejection") is None  # after an interview: ask
    assert moves_on_its_own("withdrawn", "offer") is None  # a closed stage never moves
    assert moves_on_its_own("applied", "assessment") is None  # not a sure category


VENDOR_SENT = Message(
    sender="Priya Nair <priya@brightstaffing.example>",
    subject="Re: Platform Engineer at Example Bank",
    text="Hi Ravi, I have submitted your profile to the client (Example Bank) at $68/hr C2C."
    " I will update you once I hear back.",
)
ATS_RECEIPT = Message(
    sender="Example Bank <no-reply@hire.lever.co>",
    subject="Thank you for applying",
    text="Thank you for applying to the Platform Engineer role. We have received your application.",
)


def test_co_trk_02_a_vendor_sending_the_profile_to_its_client_is_marked_not_resorted() -> None:
    vendor, receipt = signals.read(VENDOR_SENT), signals.read(ATS_RECEIPT)
    assert (vendor.category, vendor.vendor_submission) == ("confirmation", True)
    assert (receipt.category, receipt.vendor_submission) == ("confirmation", False)


def test_co_trk_02_a_vendor_submission_moves_to_submitted_by_vendor_only_forward(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(signals, "ACCURACY", PROVEN)
    assert moves_on_its_own("saved", "confirmation", vendor_submission=True) == (
        "submitted_by_vendor"
    )
    assert moves_on_its_own("applied", "confirmation", vendor_submission=True) == (
        "submitted_by_vendor"
    )
    assert moves_on_its_own("submitted_by_vendor", "confirmation", vendor_submission=True) is None
    assert moves_on_its_own("screening", "confirmation", vendor_submission=True) is None
    assert moves_on_its_own("withdrawn", "confirmation", vendor_submission=True) is None
    assert moves_on_its_own("saved", "confirmation") == "applied"  # an ordinary receipt
    assert stage_to_suggest("saved", "confirmation", vendor_submission=True) == (
        "submitted_by_vendor"
    )
    assert stage_to_suggest("interview", "confirmation", vendor_submission=True) is None
    assert stage_to_suggest("saved", "confirmation") is None  # a receipt suggests nothing
    assert stage_to_suggest("saved", "rejection") == "rejected"

"""CO-TRUST-04: a mail line that asks for ID, tax or bank papers is flagged and never drafted.
Ten fictional lines: seven asks that must be found, three look-alikes that must not be."""

import pytest

from careeros_api.mailrules import Message, find_document_requests, may_draft

ASKS = [
    # Same rule as test_documents.py line 112: a "never ask ... by email" still counts as an ask.
    "We never ask for a copy of your documents by email.",
    "Please send a scan of your passport so we can start the paperwork.",
    "Reply with the last 4 digits of your SSN to confirm your identity.",
    "To submit you to the client we need a copy of your driver's license.",
    "Share your bank details for direct deposit before your first day.",
    "Kindly attach a photo of your green card.",
    "Please email a copy of your documents today.",
    "Send us copies of all your identity documents to move forward.",
]
NOT_ASKS = [
    "We do not need your SSN.",
    "Must have a valid passport for travel to the client site.",
    "GC-EAD candidates are welcome to apply.",
    "Please find attached a copy of the documents for your review.",
    "I will send you a copy of the documents once signed.",
    "Can you review the copy of the documents I sent and sign the RTR?",
]


def mail(line: str) -> Message:
    return Message(sender="Raj <raj@techsmart.example>", subject="Java Developer", text=line)


@pytest.mark.parametrize("line", ASKS)
def test_co_trust_04_an_ask_is_flagged_with_its_own_words_and_never_drafted(line: str) -> None:
    found = find_document_requests(mail(line))
    assert found, line
    assert found[0].quote
    allowed, reason = may_draft(mail(line))
    assert allowed is False
    assert "never drafts" in reason


@pytest.mark.parametrize("line", NOT_ASKS)
def test_co_trust_04_a_look_alike_is_not_a_request(line: str) -> None:
    assert find_document_requests(mail(line)) == []

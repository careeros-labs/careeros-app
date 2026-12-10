"""The one gate the reply-drafting code asks before it offers a draft."""

from careeros_api.jobs.quality import quality_flags
from careeros_api.mailrules.documents import (
    ITEM_NAMES,
    find_document_mentions,
    find_document_requests,
)
from careeros_api.mailrules.message import Message, too_large, visible_text
from careeros_api.mailrules.senders import sender_checks
from careeros_api.mailrules.sorting import classify

# A follow-up draft only answers someone else's chaser: the person's own sent mail is never read.
DRAFTABLE = frozenset({"recruiter_outreach", "vendor_requirement", "interview", "follow_up"})


def may_draft(message: Message) -> tuple[bool, str]:
    """(True, why) when a reply draft may be offered for the person to read and send; else
    (False, the reason in plain words). Any mail that names an ID, tax or bank paper is False,
    even "we never ask for your SSN": such mail is always answered by the person."""
    if asks := find_document_requests(message):
        return False, (
            f"It asks for your {ITEM_NAMES[asks[0].item]}. CareerOS never drafts a reply to a"
            " request for ID, tax or bank papers: answer it yourself, and send such papers only"
            " after a written offer."
        )
    if names := find_document_mentions(message):
        return False, (
            f"It mentions your {ITEM_NAMES[names[0].item]} \u2014 answer this one yourself."
            " CareerOS never drafts a reply to mail about ID, tax or bank papers."
        )
    if too_large(message):
        return False, (
            "The mail is too large to check in full, so CareerOS offers no draft; read it yourself."
        )
    category = classify(message).category
    if category not in DRAFTABLE:
        return False, f"No reply draft for this kind of mail ({category.replace('_', ' ')})."
    if flags := sender_checks(message):
        return False, f"Check the sender first: {flags[0].reason}"
    if scam := [f for f in quality_flags(visible_text(message)) if f["level"] == "high"]:
        return False, f"It shows a scam sign: {scam[0]['reason']}"
    return True, "A draft may be offered; you read it and send it yourself."

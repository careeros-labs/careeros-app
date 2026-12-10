"""Rules for incoming job mail: sort it, find requests for ID papers, check the sender, and read
interview invites. Pure functions on fictional or real mail alike: no database, no network."""

from careeros_api.mailrules.documents import (
    ITEM_NAMES,
    DocumentRequest,
    find_document_mentions,
    find_document_requests,
)
from careeros_api.mailrules.drafting import may_draft
from careeros_api.mailrules.invites import InterviewProposal, propose_interview
from careeros_api.mailrules.message import (
    Attachment,
    Message,
    address_of,
    parse_eml,
    parse_gmail,
    unquoted,
    visible_text,
)
from careeros_api.mailrules.senders import SenderFlag, registrable, sender_checks, stops_draft
from careeros_api.mailrules.sorting import (
    Category,
    Evidence,
    Sorted,
    classify,
    is_mailing,
    sent_to_client,
    worth_reading,
)

__all__ = [
    "ITEM_NAMES",
    "Attachment",
    "Category",
    "DocumentRequest",
    "Evidence",
    "InterviewProposal",
    "Message",
    "SenderFlag",
    "Sorted",
    "address_of",
    "classify",
    "find_document_mentions",
    "find_document_requests",
    "is_mailing",
    "may_draft",
    "parse_eml",
    "parse_gmail",
    "propose_interview",
    "registrable",
    "sender_checks",
    "sent_to_client",
    "stops_draft",
    "unquoted",
    "visible_text",
    "worth_reading",
]

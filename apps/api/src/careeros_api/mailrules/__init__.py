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
    parse_eml,
    unquoted,
    visible_text,
)
from careeros_api.mailrules.senders import SenderFlag, sender_checks
from careeros_api.mailrules.sorting import Category, Evidence, Sorted, classify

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
    "classify",
    "find_document_mentions",
    "find_document_requests",
    "may_draft",
    "parse_eml",
    "propose_interview",
    "sender_checks",
    "unquoted",
    "visible_text",
]

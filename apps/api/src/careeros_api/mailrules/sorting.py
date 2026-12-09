# Rules ported from the old CareerOS inbox/intake.py (RULES, OUT_OF_OFFICE, BOUNCE, NO_REPLY).
"""Sort one job mail into a category by fixed rules, with the reason and the words that decided.

The first rule that fires wins. Quoted history is removed first, and only what a reader sees
counts. No AI: anything the rules do not know is "unknown"."""

import re
from dataclasses import dataclass
from typing import Literal

from careeros_api.mailjobs import HOTLIST, is_marketing, requirement_subject
from careeros_api.mailrules.documents import ITEM_NAMES, find_document_requests
from careeros_api.mailrules.message import (
    MAX_HEADER,
    Message,
    address_of,
    quote,
    unquoted,
    visible_text,
)
from careeros_api.mailrules.senders import is_alert_site, is_hiring_system

Category = Literal[
    "confirmation",
    "recruiter_outreach",
    "vendor_requirement",
    "job_alert",
    "interview",
    "assessment",
    "rejection",
    "offer",
    "document_request",
    "hotlist",
    "unknown",
]


@dataclass(frozen=True)
class Evidence:
    where: Literal["subject", "body", "sender", "header"]
    quote: str


@dataclass(frozen=True)
class Sorted:
    category: Category
    reason: str
    evidence: Evidence | None


def _rule(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.I)


_REJECTION = _rule(
    r"\b(?:(?:unable|not able|cannot|can[\u2019']t|won[\u2019']t|will not|not in a position)"
    r" to (?:extend|make|offer)[^.]{0,30}offer|rescind\w* (?:the |your )?offer"
    r"|not (?:to )?(?:be )?mov(?:e|ing) forward|will not be (?:moving forward|proceeding)"
    r"|not (?:be )?proceed(?:ing)? with your (?:application|candidacy|profile)"
    r"|decided to (?:move|proceed) (?:forward )?with other"
    r"|other candidates|position has (?:now )?been filled|no longer under consideration)"
)
_OFFER = _rule(
    r"\b(?:(?:pleased|happy|delighted|excited|thrilled) to (?:extend|offer)|offer letter"
    r"|extend (?:you )?an offer|formal offer|offer of employment"
    r"|offer you (?:the|a|this) (?:position|role|job))\b"
)
_ASSESSMENT = _rule(
    r"\b(?:online assessment|coding (?:challenge|assessment|test|exercise)|take[- ]home"
    r" (?:assignment|exercise|test|challenge|project)|technical assessment|skills? (?:assessment"
    r"|test)|hackerrank|codility|codesignal|testgorilla|complete (?:the|this|your|an?) assessment)"
)
_INTERVIEW = _rule(
    r"\b(?:phone screen(?:ing)?|screening (?:call|interview)|schedul\w* (?:an? |your |the )?"
    r"(?:interview|phone screen)|interview (?:invitation|invite|availability|slots?|confirm\w*"
    r"|(?:is|has been) (?:scheduled|confirmed|set|booked))|(?:technical|video|onsite|on-site"
    r"|panel|virtual|client|final|coding) interview|next round|invite you to (?:an? )?interview"
    r"|reschedul\w*|(?:move|push) (?:our|the|your) (?:call|interview|meeting|chat)"
    r"|new time for (?:the|our|your) (?:call|interview|meeting))"
)
_CONFIRMATION = _rule(
    r"\b(?:thank(?:s| you) for (?:applying|your application|submitting)|application (?:was |has"
    r" been )?(?:received|submitted)|received your application)"
)
_VENDOR = _rule(
    r"\b(?:c2c|corp[- ]to[- ]corp|w-?2 only|implementation partner|end[- ]client|prime vendor)\b"
    r"|\b(?:duration|rate)\s*:"
)
_OUTREACH = _rule(
    r"\b(?:came across your (?:profile|resume)|your (?:profile|resume|background|experience)\b"
    r"[^.]{0,40}\b(?:caught my (?:eye|attention)|stood out|match|fit)|(?:are|would) you (?:be )?"
    r"(?:open|interested|available) (?:to|in|for)\b|(?:we|i) (?:have|am hiring for) an? (?:\w+ )"
    r"{0,3}(?:opening|position|role|opportunity)|i[\u2019']?m hiring for|i am hiring for"
    r"|(?:i am|i[\u2019']m) a recruiter)"
)
_CALL = _rule(
    r"\b(?:initial (?:call|conversation|chat)|recruiter call|quick (?:phone )?(?:call|chat)"
    r"|(?:set up|schedule|book) a (?:quick |short )?(?:\d+[- ]minute )?(?:phone )?(?:call|chat)"
    r"|good time (?:to talk|for a call))"
)
_JOB_WORDS = _rule(
    r"\b(?:roles?|positions?|openings?|opportunit\w+|jobs?|resume|cv|candidat\w+|recruit\w*"
    r"|hiring|interview\w*|requirements?|contract|full[- ]time|client|offer|application|salary)\b"
)
_OUT_OF_OFFICE = _rule(
    r"\b(?:out of (?:the )?office|automatic reply|auto-?reply|away from (?:the office|my desk)"
    r"|on (?:annual |parental )?leave|limited access to (?:my )?e-?mail)\b"
)
_BOUNCE = _rule(
    r"^(?:mailer-daemon|postmaster)@|delivery status notification|undeliver(?:able|ed)"
    r"|mail delivery (?:failed|failure|subsystem)|returned mail|failure notice|address not found"
)
_NO_REPLY = _rule(r"no-?reply|donotreply|do-not-reply|notifications?@|mailer-daemon")
_NEWSLETTER = _rule(r"\b(?:unsubscribe|newsletter|weekly digest|daily digest)\b")
_REPLY = _rule(r"^\s*re\s*:")
_ALERT = _rule(
    r"\b(?:job alert|jobs? for you|new jobs?|jobs? (?:matching|that match|like this)|match your"
    r" preferences|recommended jobs?|jobs? you may|is hiring|top job picks|saved search)\b"
)

# Order matters; the document check sits between these (after an offer, before the rest).
_BEFORE_DOCUMENTS: tuple[tuple[Category, str, re.Pattern[str]], ...] = (
    ("rejection", "Says the application will not move forward.", _REJECTION),
    ("offer", "Makes or talks about a job offer.", _OFFER),
)
_AFTER_DOCUMENTS: tuple[tuple[Category, str, re.Pattern[str]], ...] = (
    ("assessment", "Asks you to take a test or assignment.", _ASSESSMENT),
    ("interview", "Invites you to an interview or changes its time.", _INTERVIEW),
    ("confirmation", "Confirms that an application arrived.", _CONFIRMATION),
    ("vendor_requirement", "A staffing vendor describes an open requirement.", _VENDOR),
    ("recruiter_outreach", "A recruiter reaches out about a role.", _OUTREACH),
    ("interview", "Asks for a call about the role.", _CALL),
)


def classify(message: Message) -> Sorted:
    """The category of one mail, why, and the quoted words or header that decided it."""
    subject = message.subject[:MAX_HEADER]
    body = unquoted(visible_text(message))
    address = address_of(message.sender)[1]
    if found := _not_for_a_person(message, subject, body, address):
        return found
    if is_alert_site(address) and (evidence := _find(_ALERT, subject, body)):
        return Sorted("job_alert", "A job site's alert with a list of jobs.", evidence)
    for category, reason, pattern in _BEFORE_DOCUMENTS:
        if evidence := _find(pattern, subject, body):
            return Sorted(category, reason, evidence)
    if asks := find_document_requests(message):
        where: Literal["subject", "body"] = (
            "subject" if asks[0].quote in " ".join(subject.split()) else "body"
        )
        reason = f"Asks for your {ITEM_NAMES[asks[0].item]}."
        return Sorted("document_request", reason, Evidence(where, asks[0].quote))
    if found := _vendor_mail(subject, body):
        return found
    found = _after_documents(message, subject, body, address)
    return _newsletter(message, subject, body, address, found)


def worth_reading(sender: str, subject: str) -> bool:
    """A first look from the From and Subject lines only, so other mail is never read in full:
    a hiring system or job site wrote, or the subject alone already looks like job mail."""
    address = address_of(sender[:MAX_HEADER])[1]
    if is_hiring_system(address) or is_alert_site(address):
        return True
    header_only = Message(sender=sender[:MAX_HEADER], subject=subject[:MAX_HEADER])
    return (
        bool(_JOB_WORDS.search(subject[:MAX_HEADER])) or classify(header_only).category != "unknown"
    )


def _not_for_a_person(message: Message, subject: str, body: str, address: str) -> Sorted | None:
    """Automatic answers, bounces and out-of-office notes are never job news, whatever words
    they quote back."""
    if message.auto_reply:
        return Sorted(
            "unknown",
            "An automatic reply.",
            Evidence("header", "Auto-Submitted: auto-replied"),
        )
    if _BOUNCE.search(address):
        return Sorted("unknown", "A bounce: a mail could not be delivered.", _sender(address))
    if evidence := _find(_BOUNCE, subject, "") or _find(_OUT_OF_OFFICE, subject, ""):
        return Sorted("unknown", "A bounce or out-of-office note.", evidence)
    if message.automatic and (evidence := _find(_OUT_OF_OFFICE, "", body)):
        return Sorted("unknown", "An out-of-office note.", evidence)
    return None


def _after_documents(message: Message, subject: str, body: str, address: str) -> Sorted:
    for category, reason, pattern in _AFTER_DOCUMENTS:
        if evidence := _find(pattern, subject, body):
            return Sorted(category, reason, evidence)
    return _fallback(message, subject, body, address)


def _newsletter(message: Message, subject: str, body: str, address: str, found: Sorted) -> Sorted:
    """Checked last, so it never hides an offer, interview, test, rejection or application: only
    mail from a marketing mailbox with no job word at all, sorted "unknown" or as outreach."""
    if (
        found.category not in ("unknown", "recruiter_outreach")
        or is_hiring_system(address)
        or _find(_JOB_WORDS, subject, body)
        or not is_marketing(message.sender[:MAX_HEADER], subject, body)
    ):
        return found
    return Sorted("unknown", "A newsletter or advert, not job mail.", _sender(address))


def _vendor_mail(subject: str, body: str) -> Sorted | None:
    """A hotlist, or a requirement by its subject layout. The layout decides before words in the
    body ("video interview"), unless it is a reply or the subject itself names an interview, a
    test or an application."""
    if evidence := _find(HOTLIST, subject, body):
        reason = "A vendor's list of available consultants (a hotlist), not a job."
        return Sorted("hotlist", reason, evidence)
    if (
        requirement_subject(subject)
        and not _REPLY.search(subject)
        and not any(p.search(subject) for p in (_ASSESSMENT, _INTERVIEW, _CONFIRMATION))
    ):
        reason = "A staffing vendor's requirement, by its subject line."
        return Sorted("vendor_requirement", reason, Evidence("subject", quote(subject, 0, 0)))
    return None


def _fallback(message: Message, subject: str, body: str, address: str) -> Sorted:
    machine = message.automatic or _NO_REPLY.search(address) or _NEWSLETTER.search(body)
    if not machine and (evidence := _find(_JOB_WORDS, subject, body)):
        return Sorted("recruiter_outreach", "A person writes about a job.", evidence)
    return Sorted("unknown", "No job-mail rule matched.", None)


def _find(pattern: re.Pattern[str], subject: str, body: str) -> Evidence | None:
    if m := pattern.search(subject):
        return Evidence("subject", quote(subject, m.start(), m.end()))
    if m := pattern.search(body):
        return Evidence("body", quote(body, m.start(), m.end()))
    return None


def _sender(address: str) -> Evidence:
    return Evidence("sender", address[:160])

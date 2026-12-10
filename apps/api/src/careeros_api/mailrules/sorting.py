# Rules ported from the old CareerOS inbox/intake.py (RULES, OUT_OF_OFFICE, BOUNCE, NO_REPLY).
"""Sort one job mail into a category by fixed rules, with the reason and the words that decided.

The first rule that fires wins. Quoted history is removed first, and only what a reader sees
counts. No AI: anything the rules do not know is "unknown"."""

import re
from dataclasses import dataclass, replace
from typing import Literal

from careeros_api.mailjobs import HOTLIST, ROLE_NOUN, is_marketing, requirement_subject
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
    "otp",
    "follow_up",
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
    r"\b(?:(?:unable|not able|not be able|cannot|can[\u2019']t|won[\u2019']t|will not"
    r"|not in a position) to (?:extend|make|offer)\b[^.]{0,30}\b(?:offer|position|role|job)"
    r"|rescind\w* (?:the |your )?offer|not (?:to )?(?:be )?mov(?:e|ing) forward"
    r"|(?:not|\w*n[\u2019']t) (?:to )?(?:be )?(?:extend|mak)\w* (?:you )?an offer"
    r"|(?:not|\w*n[\u2019']t|cannot|unable to) (?:to )?(?:be )?(?:mov|progress|proceed|continu|tak"
    r"|consider|pursu|advanc)\w* (?:with )?(?:your (?:application|candidacy|profile|submission)"
    r" |you |it )?(?:for )?(?:forward|further|ahead)"
    r"|(?:not|\w*n[\u2019']t) (?:to )?(?:be )?(?:proceed|continu|progress|mov)\w* with your"
    r" (?:application|candidacy|candidature|profile|submission)"
    r"|(?:not|\w*n[\u2019']t) (?:to )?(?:be )?(?:mov|invit)\w* (?:you )?to the (?:next|interview)"
    r"|decided to (?:move|proceed) (?:forward )?with other"
    r"|(?:mov\w*|proceed\w*|go|going|went|continu\w*|pursu\w*) (?:forward |ahead )?(?:with )?"
    r"(?:other|another|a different|an internal) (?:candidates?|applicants?|finalists?"
    r"|consultants?)"
    r"|(?:select\w*|chos\w*|hired?|offer\w*(?: the (?:role|position|job|post))?(?: to)?"
    r"|an offer to) (?:(?:other|another|a different|an internal) (?:candidates?|applicants?"
    r"|finalists?|consultants?)|an? (?:candidate|applicant|consultant) (?:with|whose|who)\b)"
    r"|(?:position|role|requisition) (?:has (?:now )?been|was) (?:filled|cancel+ed|closed)"
    r"|filled the (?:role|position)|no longer (?:under consideration|hiring for)"
    r"|not (?:been )?selected for (?:this|the) (?:role|position|job|post)"
    r"|(?:not|n[\u2019']t) (?:been )?short-?listed"
    r"|regret to (?:inform|tell) you(?: that)? (?:we (?:have |are |will |were )?(?:not|n[\u2019']t"
    r"|unable|decided|chosen|selected)|you (?:have |were )?not|the (?:position|role))"
    r"|passed on your (?:profile|application|candidacy)"
    # A vendor passes on the client's no: "the client rejected the profile", "not a fit".
    r"|client (?:has )?(?:rejected|declined) (?:the |your )?(?:profile|resume|candidate)"
    r"|(?:profile|resume|submission) (?:has been |was |got |is )?rejected"
    r"|feedback:? (?:is )?(?:that )?(?:you are |you[\u2019']re )?not (?:a |the )?"
    r"(?:right |good )?fit"
    r"|(?:go|going|gone|went) in (?:a )?(?:different|another) direction|not (?:to )?invite you)"
)
_OFFER = _rule(
    r"\b(?:(?:pleased|happy|delighted|excited|thrilled) to (?:extend|offer)|offer letter"
    r"|extend (?:you )?an offer|formal offer|offer of employment"
    r"|offer you (?:the|a|this) (?:[\w.+#-]+ ){0,3}(?:position|role|job|post)"
    r"|(?:written|verbal|conditional|tentative|revised|employment) offer"
    r"|offer (?:details|packet)|your offer (?:is|from)"
    r"|selected (?:you )?for the (?:[\w.+#-]+ ){0,5}(?:position|role|job)"
    r"|(?:confirmed|approved) your selection"
    # Short offers: "we want you, offer coming", "client selected you" (not for a next step),
    # "reply 'I accept'" next to the offer or its terms.
    r"|we want you(?=[.!])|offer (?:is )?coming|(?:client|they|team|manager) (?:has |have )?"
    r"selected you\b(?![^.\n]*\b(?:interview|round|test|assessment|call|screen|coding)\b)"
    r"|(?:offer|terms|package)\b[^\n]{0,80}\breply (?:with )?\W?i accept"
    r"|reply (?:with )?\W?i accept\W{0,2} (?:to |the )?(?:offer|terms|package))\b"
)
# "They're offering $88/hr" is an offer only with good news and no ad wording: a vendor's ad
# says the same ("They're offering $70/hr C2C. Interested? Send your resume.").
_OFFERING = _rule(
    r"\b(?:(?:they[\u2019']re|they are) offering (?:you )?\$|client is offering you\b)"
)
_GOOD_NEWS = _rule(r"\b(?:good news|great news|congrat\w*|offer|package|salary)\b")
_AD = _rule(
    r"\binterested\?|\b(?:is hiring|are hiring|(?:send|share|forward) (?:me )?(?:your|an?)"
    r" (?:updated )?(?:resume|cv|profile)|job description|requirement)\b"
)
_ASSESSMENT = _rule(
    r"\b(?:online assessment|coding (?:challenge|assessment|test|exercise)|take[- ]home"
    r" (?:assignment|exercise|test|challenge|project)|technical assessment|skills? (?:assessment"
    r"|test)|hackerrank|codility|codesignal|testgorilla|complete (?:the|this|your|an?) assessment"
    r"|(?:written|practical|short|small|design|python|sql|java|technical|online|pre-screen"
    r"|hands-on|video) (?:[\w-]+ )?(?:exercise|test|assessment|challenge|lab|questionnaire)\b"
    r"|(?:complete|take|do|try|finish) (?:the |this |your |an? |our )?(?:[\w-]+ ){0,3}"
    r"(?:test|assessment|assignment)\b|(?:complete|submit|prepare) (?:a |the |our |this )?"
    r"(?:short |written )?case study)"
)
_INTERVIEW = _rule(
    r"\b(?:phone screen(?:ing)?|screening (?:call|interview)|schedul\w* (?:an? |your |the )?"
    r"(?:interview|phone screen)|interview (?:invitation|invite|availability|slots?|confirm\w*"
    r"|(?:is|has been) (?:scheduled|confirmed|set|booked))|(?:technical|video|onsite|on-site"
    r"|panel|virtual|client|final|coding|phone|second|first) interview|next round"
    r"|invite you (?:to|for) (?:an? |the |your )?(?:[\w-]+ ){0,3}interview|invitation:? interview"
    r"|interview (?:request|tomorrow)|(?:your|our) (?:[\w-]+ ){0,2}interview is\b"
    r"|(?:like|love|want\w*) to (?:interview you|do an? (?:[\w-]+ ){0,2}interview"
    r"|have you in for an? interview)|next step (?:is |: ?)?(?:an? )?(?:[\w-]+ ){0,2}interview"
    r"|reschedul\w*|(?:move|push) (?:our|the|your) (?:call|interview|meeting|chat)"
    r"|new time for (?:the|our|your) (?:call|interview|meeting))"
)
_CONFIRMATION = _rule(
    r"\b(?:thank(?:s| you) for (?:applying|your application|submitting)|application (?:was |has"
    r" been )?(?:received|submitted)|received your application|your application\b[^.]{0,80}"
    r"\b(?:was|has been) (?:successfully )?(?:received|submitted)"
    # A vendor sent the profile on: "I have submitted your profile to the client".
    r"|(?:submitted|forwarded) (?:your (?:profile|resume|candidacy)|you) to (?:the |my |our )?"
    r"(?:end[- ])?client|(?:profile|resume) (?:has been|was) (?:submitted|forwarded) to (?:the |my"
    r" |our )?(?:end[- ])?client)"
)
# A receipt that explains the steps ahead names interviews without arranging one.
_PROCESS = _rule(
    r"\b(?:what to expect|(?:our|the|hiring|interview) process\b|next steps? (?:are|include)"
    r"|how it works|(?:usually|typically) (?:includes?|involves?|consists?))"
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
    r"|(?:i am|i[\u2019']m) a recruiter|if (?:this|it) (?:is|sounds) of interest"
    r"|(?:working on|leading) a (?:\w+ )?search)"
)
_CALL = _rule(
    r"\b(?:initial (?:call|conversation|chat)|recruiter call|quick (?:phone )?(?:call|chat)"
    r"|(?<!happy to )(?<!glad to )(?:set up|schedule|book) a (?:quick |short )?(?:\d+[- ]minute )?"
    r"(?:phone )?(?:call|chat)"
    r"|good time (?:to talk|for a call)|(?:availability|available|free) for a (?:quick |short )?"
    r"(?:phone )?call"
    # A call that already has a time: "the call tomorrow at 3 PM".
    r"|(?:call|chat) (?:(?:today|tomorrow|on \w+day) )?at \d{1,2}(?::\d\d)? ?[ap]\.?m\b)"
)
# A one-time code or a sign-in / verify link. Not a meeting passcode or an application ID.
_CODE = _rule(
    r"\b(?:(?:verification|security|one[- ]time|log-?in|sign[- ]?in|access|authentication"
    r"|temporary) (?:code|pin|password|link)|otp|magic link|\d{4,8} is your (?:\w+ )?code"
    r"|your (?:\w+ )?code (?:is|below)|(?:use|enter) (?:this |the |the following )?code"
    r"|(?:verify|confirm) (?:your )?(?:new )?(?:e-?mail|account|identity|registration)"
    r"|activate your (?:account|profile)|reset (?:your |the )?password)\b"
)
# What a code looks like: 4+ digits (482 913), a mix of 2+ letters and 2+ digits (AB12-CD34),
# or capitals right after "code"/"OTP" (Code: ABCDEF). "H-1B", "W2" and "I-140" stay.
# The look-aheads stop after 20 characters: unbounded, they re-read a long "a-a-a-" chain from
# every word edge (50k characters took seconds).
_CODE_VALUE = re.compile(
    r"(?P<label>\b(?i:code|otp|pin|passcode|password)(?:\s+is)?\s*:?\s*)[A-Z0-9][A-Z0-9-]{3,}\b"
    r"|\d(?:[ -]?\d){3,}"
    r"|\b(?=[A-Za-z-]{0,20}\d[A-Za-z-]{0,20}\d)(?=[\d-]{0,20}[A-Za-z][\d-]{0,20}[A-Za-z])"
    r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
)
# Chasing an answer or giving a status with no new step: "following up on my application",
# "no update yet from the client", "I will update you by Friday".
_FOLLOW_UP = _rule(
    r"\b(?:follow(?:ing)?[- ]up (?:on|regarding|about)|any (?:update|news)|checking in"
    r"|touching base|circling back|(?:gentle|friendly) reminder|no (?:update|news|feedback"
    r"|decision) yet|(?:have|haven)[\u2019']?t heard back|still (?:waiting|reviewing|in review"
    r"|under review|being (?:reviewed|considered))|(?:feedback|decision) is (?:still )?pending"
    r"|waiting (?:on|for) (?:the )?(?:client|feedback|decision|an? update)|keep you posted"
    r"|(?:will|i[\u2019']ll|we[\u2019']ll) (?:update you|get back to you|be in touch))\b"
)
# A status note is about hiring only with one of these; "contract", "client" or "offer" alone
# also fit a catering order or an office lease.
_HIRING_WORDS = _rule(
    r"\b(?:roles?|positions?|openings?|jobs?|resume|cv|candidat\w+|recruit\w*|hiring"
    r"|interview\w*|applica(?:tion|nt)s?|submissions?|profile|reqs?|requisitions?)\b"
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
# An if-clause only says what may happen: "If selected, we will schedule a phone screen."
_IF = _rule(r"\b(?:if|should|once|whether|unless|might)\b")
_NOT_BEFORE = _rule(r"(?:\bnot|\bnever|n[\u2019']t)(?:\s+\w+){0,2}\s*$")
# A new clause ends the if-clause: "Should you apply again, ... but we have decided ...".
_NEW_CLAUSE = _rule(r"[;:]|\b(?:but|however|although)\b")
# A reply or forward keeps the old subject; only the new text decides what it says.
_ANSWER = _rule(r"^\s*(?:re|fwd?|aw|sv)\s*:")
_NO_REPLY = _rule(r"no-?reply|donotreply|do-not-reply|notifications?@|mailer-daemon")
_NEWSLETTER = _rule(r"\b(?:unsubscribe|newsletter|weekly digest|daily digest)\b")
_REPLY = _rule(r"^\s*re\s*:")
# A list of jobs; "is hiring" also starts an alert, but a vendor's ad says it too.
_JOB_LIST = _rule(
    r"\b(?:job alert|jobs? for you|new jobs?|jobs? (?:matching|that match|like this)|match your"
    r" preferences|recommended jobs?|jobs? you may|top job picks|saved search)\b"
)
_ALERT = _rule(rf"{_JOB_LIST.pattern}|\bis hiring\b")

# A vendor's ad in the body: "My client needs a Java developer in Dallas, $70/hr W2, 12 months.
# Interested?" It names a role, at least two of these terms and asks for a resume or an answer.
_AD_TERMS = (
    _rule(
        r"(?:\$\s?\d[\d,.]*(?:\s?(?:-|\u2013|to)\s?\$?\d[\d,.]*)?|\b\d{2,3})\s?"
        r"(?:/\s?h(?:ou)?r\b|per h(?:ou)?r\b|an hour\b|hourly\b)"
    ),
    _rule(r"\b(?:c2c|corp[- ]to[- ]corp|w-?2|1099)\b"),
    _rule(r"\b\d{1,2}\s?\+?\s?(?:months?|mos?)\b|\b(?:long[- ]term|contract|c2h)\b"),
    _rule(r"\b(?:on-?site|remote|hybrid)\b|(?-i:\b[A-Z][a-z]+(?: [A-Z][a-z]+)?, [A-Z]{2}\b)"),
    _rule(r"\b(?:my|our|end|direct)[- ]client\b|\bimplementation partner\b|\bprime vendor\b"),
)
_AD_ASK = _rule(
    r"\binterested\?|\bif (?:you are |you[\u2019']re )?interested\b|\brate confirmation\b"
    r"|\b(?:send|share|forward|e-?mail|revert with)\b[^.?!\n]{0,25}\b(?:resume|cv)\b"
)

_INVITES = "Invites you to an interview or changes its time."
_SCHEDULING = _rule(
    r"\b(?:invit\w* you|(?:re)?schedul\w*|availability|slots?|(?:is|has been) (?:confirmed"
    r"|scheduled|booked|set) for|new time|(?:move|push) (?:our|the|your) (?:call|interview"
    r"|meeting|chat))"
)
# Order matters; the document check sits between these (after an offer, before the rest).
_BEFORE_DOCUMENTS: tuple[tuple[Category, str, re.Pattern[str]], ...] = (
    ("rejection", "Says the application will not move forward.", _REJECTION),
    ("offer", "Makes or talks about a job offer.", _OFFER),
)
_AFTER_DOCUMENTS: tuple[tuple[Category, str, re.Pattern[str]], ...] = (
    ("assessment", "Asks you to take a test or assignment.", _ASSESSMENT),
    ("interview", _INVITES, _INTERVIEW),
    ("otp", "A one-time code or a sign-in link.", _CODE),
    ("confirmation", "Confirms that an application arrived.", _CONFIRMATION),
    ("vendor_requirement", "A staffing vendor describes an open requirement.", _VENDOR),
    ("recruiter_outreach", "A recruiter reaches out about a role.", _OUTREACH),
    ("follow_up", "Asks for or gives a status, with no new step.", _FOLLOW_UP),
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
    deciding = "" if _ANSWER.match(subject) else subject
    for category, reason, pattern in _BEFORE_DOCUMENTS:
        if evidence := _stated(pattern, deciding, body):
            # Arranging an interview in the same mail wins over a no ("we regret ... we need to
            # reschedule your interview"); a mention of a past interview does not.
            if category == "rejection" and (moved := _stated(_SCHEDULING, deciding, body, True)):
                return Sorted("interview", _INVITES, moved)
            return Sorted(category, reason, evidence)
    if (
        (evidence := _stated(_OFFERING, deciding, body))
        and _find(_GOOD_NEWS, subject, body)
        and not _find(_AD, subject, body)
    ):
        return Sorted("offer", "Makes or talks about a job offer.", evidence)
    if asks := find_document_requests(message):
        where: Literal["subject", "body"] = (
            "subject" if asks[0].quote in " ".join(subject.split()) else "body"
        )
        reason = f"Asks for your {ITEM_NAMES[asks[0].item]}."
        return Sorted("document_request", reason, Evidence(where, asks[0].quote))
    if found := _vendor_mail(subject, body):
        return found
    found = _after_documents(message, deciding, subject, body, address)
    if found.category == "recruiter_outreach" and (ad := _vendor_ad(deciding, subject, body)):
        return ad
    return _newsletter(message, subject, body, address, found)


def holds_code(message: Message) -> bool:
    """The mail names a one-time code or a sign-in link, whatever its category."""
    return bool(_find(_CODE, message.subject[:MAX_HEADER], visible_text(message)))


def hide_codes(text: str) -> str:
    """text with anything that looks like a one-time code replaced by [code]."""
    return _CODE_VALUE.sub(lambda m: f"{m['label'] or ''}[code]", text)


def is_mailing(message: Message) -> bool:
    """Sent to a list (it offers an unsubscribe): it may be job mail, but it is never sure enough
    news about the person's own application to move a stage without them."""
    body = unquoted(visible_text(message))
    return bool(_NEWSLETTER.search(message.subject[:MAX_HEADER]) or _NEWSLETTER.search(body))


def worth_reading(sender: str, subject: str) -> bool:
    """A first look from the From and Subject lines only, so other mail is never read in full:
    a hiring system or job site wrote, or the subject alone already looks like job mail."""
    address = address_of(sender[:MAX_HEADER])[1]
    if is_hiring_system(address) or is_alert_site(address):
        return True
    header_only = Message(sender=sender[:MAX_HEADER], subject=subject[:MAX_HEADER])
    return (
        bool(_JOB_WORDS.search(subject[:MAX_HEADER]))
        # A code subject alone ("Your verification code") is as likely a bank's.
        or classify(header_only).category not in ("unknown", "otp")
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


def _after_documents(
    message: Message, deciding: str, subject: str, body: str, address: str
) -> Sorted:
    for category, reason, pattern in _AFTER_DOCUMENTS:
        if evidence := _stated(pattern, deciding, body):
            # Without a hiring word it is anyone's "any update?"; a call is a next step.
            if pattern is _FOLLOW_UP and (
                not _find(_HIRING_WORDS, subject, body) or _stated(_CALL, deciding, body)
            ):
                continue
            if pattern is _CODE:
                return Sorted(category, reason, replace(evidence, quote=hide_codes(evidence.quote)))
            if (
                pattern is _INTERVIEW
                and (receipt := _stated(_CONFIRMATION, deciding, body))
                and _find(_PROCESS, subject, body)
                and not _stated(_SCHEDULING, deciding, body)
            ):
                return Sorted("confirmation", "Confirms that an application arrived.", receipt)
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


def _vendor_ad(deciding: str, subject: str, body: str) -> Sorted | None:
    """A vendor's job ad written in the body. Never good news about an offer ("they're offering
    you $88/hr"), a mailing or a job alert."""
    if (
        not _find(ROLE_NOUN, subject, body)
        or not _find(_AD_ASK, subject, body)
        or _find(_NEWSLETTER, subject, body)
        or _find(_JOB_LIST, subject, body)
        or (_stated(_OFFERING, deciding, body) and _find(_GOOD_NEWS, subject, body))
    ):
        return None
    terms = [found for p in _AD_TERMS if (found := _find(p, subject, body))]
    if len(terms) < 2:
        return None
    reason = "A staffing vendor's job ad: a role, its terms and an ask for a resume."
    return Sorted("vendor_requirement", reason, terms[0])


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


def _stated(
    pattern: re.Pattern[str], subject: str, body: str, said_not: bool = False
) -> Evidence | None:
    """The first match that is not inside an if-clause of its own clause; with said_not, also
    not right after a "not" ("decided not to invite you")."""
    places: tuple[tuple[Literal["subject", "body"], str], ...] = (
        ("subject", subject),
        ("body", body),
    )
    for where, text in places:
        for m in pattern.finditer(text):
            start = max(text.rfind(end, 0, m.start()) for end in ".!?\n") + 1
            for clause in _NEW_CLAUSE.finditer(text, start, m.start()):
                start = clause.end()
            if said_not and _NOT_BEFORE.search(text[max(start, m.start() - 40) : m.start()]):
                continue
            if not _IF.search(text, start, m.start()):
                return Evidence(where, quote(text, m.start(), m.end()))
    return None


def _sender(address: str) -> Evidence:
    return Evidence("sender", address[:160])

"""What CareerOS keeps from one job mail besides its sealed text, and which application it is
about. Pure rules: no database, no network, no AI.

- The category in the product's words (MailCategory), mapped from the mail rules' names.
- The rules' one-line reason: a fixed sentence written by code, never words from the mail.
- Sender warnings as codes; FLAG_WORDS says each in plain words without the mail's own text.
- The first ID, tax or bank paper the mail names, and an interview time it proposes.
- Which applications the mail may be about: the company (by name, the address it writes from,
  or a vendor that sent the job) and every word of the job title must both be in the mail.
"""

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from careeros_api import mailrules
from careeros_api.applications import ApplicationStage
from careeros_api.jobs.quality import FREE_MAIL

MailCategory = Literal[
    "confirmation",
    "recruiter_outreach",
    "interview",
    "assessment",
    "info_request",
    "rejection",
    "offer",
    "otp",
    "follow_up",
    "unknown",
]
# A vendor's requirement is a recruiter reaching out about a role. A board's alert is not mail
# from a person: it is kept only for the jobs it holds (kind "job_alert"). A hotlist offers a
# vendor's own consultants, not a job for the person: "unknown", so it is never kept.
CATEGORY: dict[mailrules.Category, MailCategory] = {
    "confirmation": "confirmation",
    "recruiter_outreach": "recruiter_outreach",
    "vendor_requirement": "recruiter_outreach",
    "job_alert": "unknown",
    "interview": "interview",
    "assessment": "assessment",
    "rejection": "rejection",
    "offer": "offer",
    "document_request": "info_request",
    "hotlist": "unknown",
    "unknown": "unknown",
}
# Mail of these categories suggests moving its application; the person confirms every move.
STAGE_FOR: dict[str, ApplicationStage] = {
    "assessment": "assessment",
    "interview": "interview",
    "offer": "offer",
    "rejection": "rejected",
}
# With "move stages automatically" on, only these moves may happen without the person.
SURE_MOVES: dict[str, ApplicationStage] = {
    "confirmation": "applied",
    "interview": "interview",
    "offer": "offer",
    "rejection": "rejected",
}
# ...and only a category with enough proof on made-up mail written without reading the rules,
# and never used to fix them (tests/mailrules/blind3_mail.json, `make mail-accuracy-gate`): the
# Wilson 95% lower bound of "named right / named" must reach this. A wrong rejection hides a live
# job, so it needs more. The earlier sets shaped the rules, so they are reports only.
ACCURACY_FILE = Path(__file__).resolve().parents[3] / "rules" / "mail_accuracy_gate.json"


def load_accuracy(path: Path) -> dict[str, Any]:
    """The gate's results; no file or an empty one proves nothing, so nothing moves."""
    text = path.read_text() if path.exists() else ""
    return json.loads(text) if text.strip() else {"mails": 0, "categories": {}}


ACCURACY: dict[str, Any] = load_accuracy(ACCURACY_FILE)
SURE_BOUND = {"confirmation": 0.80, "interview": 0.80, "offer": 0.80, "rejection": 0.90}
# Even with it on, a rejection asks until the person has confirmed this many rejection
# suggestions since they last undid an automatic rejection or dismissed a rejection
# suggestion: a wrong one hides a live job.
WARMUP_REJECTIONS = 10
OPEN_STAGES: tuple[ApplicationStage, ...] = (
    "saved",
    "applied",
    "submitted_by_vendor",
    "screening",
    "assessment",
    "interview",
    "offer",
    "negotiating",
)


# A vendor's "I have submitted your profile to the client" is a receipt too, but it says more.
VENDOR_SUBMITTED: ApplicationStage = "submitted_by_vendor"


def moves_on_its_own(
    current: str, category: str, vendor_submission: bool = False
) -> ApplicationStage | None:
    """The stage a mail of this category moves an application to without asking, or None:
    only forward, only from an open stage, and a rejection only before an interview (a
    rejection after an invite goes to the person)."""
    target = VENDOR_SUBMITTED if vendor_submission else SURE_MOVES.get(category)
    if target is None or current not in OPEN_STAGES or not tested_sure(category):
        return None
    limit = "interview" if target == "rejected" else target
    return target if OPEN_STAGES.index(current) < OPEN_STAGES.index(limit) else None


def stage_to_suggest(
    current: str | None, category: str, vendor_submission: bool = False
) -> ApplicationStage | None:
    """The move a mail suggests. An ordinary receipt suggests none; a vendor submission suggests
    submitted_by_vendor, and only forward from an open stage."""
    if not vendor_submission:
        return STAGE_FOR.get(category)
    ahead = current in OPEN_STAGES and OPEN_STAGES.index(current) < OPEN_STAGES.index(
        VENDOR_SUBMITTED
    )
    return VENDOR_SUBMITTED if ahead else None


def lower_bound(right: int, named: int, z: float = 1.96) -> float:
    """The Wilson score interval's lower end for right / named: with few named mails even a
    perfect score proves little (12 of 12 gives 0.757). 0 when nothing was named."""
    if not named:
        return 0.0
    p, zz = right / named, z * z / named
    return (p + zz / 2 - z * math.sqrt(p * (1 - p) / named + zz / (4 * named))) / (1 + zz)


def tested_sure(category: str) -> bool:
    """On the blind test mail, the proof for this category reaches its bound."""
    row = ACCURACY["categories"].get(category)
    needed = SURE_BOUND.get(category)
    if row is None or needed is None:
        return False
    return lower_bound(row["caught"], row["called"]) >= needed


THREAD_REPLY = "A reply in a conversation you already have in CareerOS."
MailDirection = Literal["received", "sent"]
FLAG_WORDS = {
    "sender_unreadable": "The sender's address cannot be read, so nobody can tell who sent this.",
    "name_shows_other_address": "The sender's name shows a different address from the one the"
    " mail really comes from.",
    "free_mail_claims_company": "It says it is from a big company but writes from a free mail"
    " address.",
    "name_domain_mismatch": "The sender's name names a company, but the address is not that"
    " company's.",
    "brand_in_domain": "The sender's address uses a well-known name that is not its own.",
    "lookalike_domain": "The sender's address looks like a well-known one but is a different"
    " address.",
    "reply_to_differs": "Your answer would go to a different address from the one that sent"
    " this mail.",
    "dmarc_fail": "Gmail says this mail failed the sender's own check, so someone else may have"
    " sent it.",
    "spf_dkim_fail": "Gmail could not confirm that the sender's address really sent this mail.",
    "auth_missing": "This mail has no sender check from Gmail, so who sent it is not confirmed.",
}
CHECK_SENDER = "Check who sent this before you answer."
MAX_FLAGS = 10
# A stored flag ending in this is only a note (SenderFlag.weak). A bare code is strong, so a row
# stored before strength was kept stays on the safe side.
WEAK = ":weak"


@dataclass(frozen=True)
class Signals:
    category: MailCategory
    reason: str
    sender_flags: tuple[str, ...]
    document_item: str | None  # a key of mailrules.ITEM_NAMES
    interview: mailrules.InterviewProposal | None
    mailing: bool = False  # sent to a list: never moves a stage on its own
    vendor_submission: bool = False  # a receipt from a vendor that sent the profile to its client


def read(message: mailrules.Message) -> Signals:
    found = mailrules.classify(message)
    category = CATEGORY[found.category]
    mentions = mailrules.find_document_mentions(message)
    checks = mailrules.sender_checks(message)
    flags = dict.fromkeys(f.code + (WEAK if f.weak else "") for f in checks)
    proposal = mailrules.propose_interview(message)[0] if category == "interview" else None
    return Signals(
        category=category,
        reason=found.reason[:200],
        sender_flags=tuple(flags)[:MAX_FLAGS],
        document_item=mentions[0].item if mentions else None,
        interview=proposal,
        mailing=mailrules.is_mailing(message),
        vendor_submission=category == "confirmation" and mailrules.sent_to_client(message),
    )


SENT = Signals(
    category="unknown",
    reason="Mail you sent about a job.",
    sender_flags=(),
    document_item=None,
    interview=None,
)


def stage_for(
    category: str, direction: MailDirection, current: str | None, vendor_submission: bool = False
) -> ApplicationStage | None:
    """The stage a mail suggests for its application, or None. Mail the person sent about a job
    they only saved suggests they applied; the person confirms every move."""
    if current is None:
        return None
    if direction == "sent":
        return "applied" if current == "saved" else None
    stage = stage_to_suggest(current, category, vendor_submission)
    return None if stage == current else stage


def warnings(flags: Iterable[str]) -> list[str]:
    words = (FLAG_WORDS.get(code.removesuffix(WEAK), CHECK_SENDER) for code in flags)
    return list(dict.fromkeys(words))


def strong(flags: Iterable[str]) -> list[str]:
    """The stored flags that stop a reply draft."""
    return [code for code in flags if not code.endswith(WEAK)]


def known_sender(address: str, senders: set[str]) -> bool:
    """The address, or another address at the same company (not a free mail service), already
    sent the person job mail."""
    if not address:
        return False
    if address in senders:
        return True
    domain = address.rpartition("@")[2]
    if not domain or domain in FREE_MAIL:
        return False
    company = mailrules.registrable(domain)
    return any(mailrules.registrable(s.rpartition("@")[2]) == company for s in senders)


@dataclass(frozen=True)
class Candidate:
    application_id: UUID
    title: str
    company: str | None
    company_domain: str | None
    vendor_addresses: tuple[str, ...]  # who sent this job by mail


_WORD = re.compile(r"[a-z0-9+#]+")
_TITLE_FILLER = frozenset(
    {"a", "an", "and", "at", "for", "i", "ii", "iii", "in", "jr", "junior", "lead", "of"}
    | {"remote", "senior", "sr", "the", "to", "with", "hybrid", "onsite", "contract"}
)
_COMPANY_FILLER = frozenset({"co", "company", "corp", "corporation", "group", "inc", "llc", "ltd"})


def matching(candidates: Iterable[Candidate], message: mailrules.Message) -> list[UUID]:
    """The applications this mail may be about, by rules only."""
    name, address = mailrules.address_of(message.sender)
    domain = mailrules.registrable(address.rpartition("@")[2]) if "@" in address else ""
    body = mailrules.unquoted(mailrules.visible_text(message))
    words = f" {' '.join(_words(f'{name} {message.subject} {body}'))} "
    return [
        c.application_id
        for c in candidates
        if _company_in(c, words, address, domain) and _title_in(c.title, words)
    ]


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _title_in(title: str, words: str) -> bool:
    wanted = [w for w in _words(title) if w not in _TITLE_FILLER]
    return bool(wanted) and all(f" {w} " in words for w in wanted)


def _company_in(c: Candidate, words: str, address: str, domain: str) -> bool:
    for vendor in c.vendor_addresses:
        vendor_domain = vendor.rpartition("@")[2]
        if vendor == address or (
            vendor_domain not in FREE_MAIL and mailrules.registrable(vendor_domain) == domain
        ):
            return True
    if c.company_domain and domain and mailrules.registrable(c.company_domain) == domain:
        return True
    name = [w for w in _words(c.company or "") if w not in _COMPANY_FILLER]
    if not name:
        return False
    return f" {' '.join(name)} " in words or (
        bool(domain) and domain.split(".")[0] == "".join(name)
    )

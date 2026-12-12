"""A verdict on one vendor or recruiter mail, with every reason and the mail's own words. Rules
only: no database, no network, no AI. Mail text is untrusted: it is only read, never obeyed.

Verdicts: requirement (a concrete role, no warning sign), recruiter note (a recruiter reaching out
without the details), spam (a hotlist or a mass mailing), scam risk, and unsure when nothing is
clear. The sender checks and the ID/bank paper finder come from mailrules; the rest are small
bounded patterns here (every gap is limited, and the text is cut, so hostile mail stays fast).
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from careeros_api import mailrules
from careeros_api.jobs.requisitions import end_client_said
from careeros_api.mail import signals
from careeros_api.mailrules.message import all_text, quote

Verdict = Literal["requirement", "recruiter note", "spam", "scam risk", "unsure"]
MAX_REASONS = 12
MAX_JSON = 4_000  # the stored column holds at most 4096 bytes


@dataclass(frozen=True)
class Reason:
    code: str
    text: str  # a fixed sentence written by CareerOS
    quote: str  # the mail's own words that show it


@dataclass(frozen=True)
class Triage:
    verdict: Verdict
    reasons: tuple[Reason, ...]


_NO = r"(?<!\bno )(?<!\bnever )(?<!\bwithout )(?<!\bzero )"
_FEE = re.compile(
    _NO
    + r"(?<!\bwe pay the )\b(?:marketing|training|placement|registration|onboarding"
    + r"|processing|certification"
    r"|equipment|software|security)\s{1,3}(?:package|fees?|charges?|costs?|deposit)\b"
    r"|(?<!\bwe )\bpay\s{1,3}(?:an? |the )(?:[a-z-]{1,20} ){0,3}"
    r"(?:fee|(?<!direct )deposit|package)\b"
    r"|(?<!\bwe )\bpay\s{1,3}(?:[a-z-]{1,20} ){0,3}fee\b"
    r"|\b\d{1,2}\s?% of (?:your |the )?(?:first )?(?:salary|pay|earnings|rate)\b|\bfee of \$",
    re.I,
)
_PAYROLL = re.compile(r"direct deposit", re.I)
# a bank named as end client ("Bank of America") is not a bank-details ask
_BANKISH = re.compile(r"\bbank\b(?! of\b)|\b(?:routing|void|account (?:number|no))", re.I)
_MONEY = re.compile(
    r"\bgift ?cards?\b|\b(?:bitcoin|crypto(?:currency)?|usdt|western union|money order)\b"
    r"|(?<!background )(?<!credit )\b(?:deposit|cash)\s{1,3}(?:the|this|that|it|a|your)"
    r"(?:\s{1,3}[a-z]{1,15})?\s{1,3}che(?:que|ck)s?\b"
    r"|\bmail(?:ed)?\s{1,3}(?:you\s{1,3})?(?:the|a)\s{1,3}che(?:que|ck)s?\b"
    r"|(?<!background )(?<!credit )\bche(?:que|ck)s?\b[^.\n]{0,40}\b(?:to|and)\s{1,3}"
    r"(?:deposit|cash)\s{1,3}(?:it|the|this)\b"
    r"|\bcashier[\u2019']?s che(?:que|ck)s?\b"
    r"|\b(?<!background )(?<!background-)(?<!credit )(?<!reference )(?<!drug )(?<!e-verify )"
    r"(?<!e verify )(?<!employment )"
    r"che(?:que|ck)s?\b[^\n]{0,60}\b(?:deposit|cash)\s{1,3}(?:it|the|this)\b",
    re.I,
)
_CHAT = re.compile(
    r"\b(?:only|add me|move|continue|switch|chat|interview|text me|contact me)\b[^.\n]{0,50}"
    r"\b(?:telegram|whatsapp)\b|\b(?:telegram|whatsapp)\b[^.\n]{0,50}\b(?:only|interview|chat)\b",
    re.I,
)
_RATE = re.compile(r"\$\s?(\d{2,3})(?:\.\d{1,2})?\s?(?:/|per )\s?(?:hr|hour)\b", re.I)
_PHONE = re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)")
_TERM = re.compile(r"\b\d{1,2}\+?\s?(?:months?|mos)\b|\b\d{1,2}\s?(?:years?|yrs)\b", re.I)
ABOVE_MARKET = 150  # dollars an hour; far above what a contract developer is paid

_TEXT = {
    "pay_to_work": "Asks you to pay a fee, a package or a share of your pay. A real employer or"
    " vendor does not charge you.",
    "cheque_gift_crypto": "Talks about a cheque to cash, gift cards, crypto or a money transfer."
    " This is a common scam.",
    "ssn_early": "Asks for your Social Security number in a first mail, before any interview.",
    "bank_early": "Asks for your bank details in a first mail, before any interview or offer.",
    "id_early": "Asks for an ID paper before any interview or written offer.",
    "chat_only": "Wants to move the talk to Telegram or WhatsApp.",
    "pay_above_market": "The pay is far above the market and no end client is named.",
    "good_end_client": "Names the end client.",
    "good_callback": "Gives a phone number to call back.",
    "good_rate": "States a rate.",
    "good_term": "States how long the contract runs.",
    "spam_hotlist": "A list of consultants for sale, not a job for you.",
    "spam_mailing": "Sent to a list, with no concrete role for you.",
}
_HARD = frozenset({"pay_to_work", "cheque_gift_crypto", "ssn_early", "bank_early"})
_ID_ITEMS = frozenset({"passport", "id_card", "a_number"})


def triage(message: mailrules.Message) -> Triage:
    text = all_text(message)
    reasons = [*_sender(message), *_content(message, text)]
    soft = [r for r in reasons if r.code not in _HARD]
    hard = [r for r in reasons if r.code in _HARD]
    good = [r for r in _good(text)]
    sorted_ = mailrules.classify(message)
    if hard or len(soft) >= 2:
        verdict: Verdict = "scam risk"
    elif soft:
        verdict = "unsure"
    elif sorted_.category == "hotlist":
        reasons.append(Reason("spam_hotlist", _TEXT["spam_hotlist"], message.subject[:160]))
        verdict = "spam"
    elif mailrules.is_mailing(message) and len(good) < 2:
        reasons.append(Reason("spam_mailing", _TEXT["spam_mailing"], message.subject[:160]))
        verdict = "spam"
    elif sorted_.category in ("vendor_requirement", "recruiter_outreach"):
        verdict = "requirement" if len(good) >= 2 else "recruiter note"
    else:
        verdict = "unsure"
    reasons += good
    return Triage(verdict, tuple(reasons[:MAX_REASONS]))


def _sender(message: mailrules.Message) -> list[Reason]:
    # Only the strong flags: a weak one is a note and alone says little.
    return [
        Reason(
            f"sender_{f.code}",
            signals.FLAG_WORDS.get(f.code, f.reason)[:200],
            f.quote[:160],
        )
        for f in mailrules.sender_checks(message)
        if not f.weak
    ]


def _content(message: mailrules.Message, text: str) -> list[Reason]:
    found: list[Reason] = []
    pairs = (("pay_to_work", _FEE), ("cheque_gift_crypto", _MONEY), ("chat_only", _CHAT))
    for code, pattern in pairs:
        m = pattern.search(text)
        if m:
            found.append(Reason(code, _TEXT[code], quote(text, m.start(), m.end())))
    asked = {r.item: r for r in mailrules.find_document_requests(message)}
    for item, code in (("ssn", "ssn_early"), ("bank", "bank_early")):
        # Payroll talk ("check your direct deposit details") is not a first-mail bank ask
        # unless the asking sentence itself names bank details.
        payroll = _PAYROLL.search(asked[item].quote) if item in asked else None
        if item == "bank" and payroll and not _BANKISH.search(asked[item].quote):
            continue
        if item in asked:
            found.append(Reason(code, _TEXT[code], asked[item].quote))
    ids = [r for r in asked.values() if r.item in _ID_ITEMS]
    if ids:
        found.append(Reason("id_early", _TEXT["id_early"], ids[0].quote))
    rate = _RATE.search(text)
    if rate and int(rate[1]) >= ABOVE_MARKET and end_client_said(text) is None:
        found.append(
            Reason("pay_above_market", _TEXT["pay_above_market"], quote(text, *rate.span()))
        )
    return found


def _good(text: str) -> list[Reason]:
    out: list[Reason] = []
    client = end_client_said(text)
    if client:
        out.append(Reason("good_end_client", _TEXT["good_end_client"], client[1][:160]))
    for code, pattern in (("good_callback", _PHONE), ("good_rate", _RATE), ("good_term", _TERM)):
        m = pattern.search(text)
        if m:
            out.append(Reason(code, _TEXT[code], quote(text, m.start(), m.end())))
    return out


def stored(message: mailrules.Message) -> dict[str, Any]:
    """The verdict as the mail row keeps it (jsonb, at most 4096 bytes): the verdict and its
    reasons, fewest last-in reasons dropped first when the text is too long."""
    t = triage(message)
    reasons = [{"code": r.code, "text": r.text, "quote": r.quote} for r in t.reasons]
    while len(json.dumps(reasons)) > MAX_JSON:
        reasons.pop()
    return {"verdict": t.verdict, "reasons": reasons}

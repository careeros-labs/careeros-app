# Rules and test sentences ported from the old CareerOS legit.py and org_signals.json.
"""Warning signs in a posting, each with the posting's own words as proof.

"high": a scam sign (a fee, a fake cheque, a chat app, a text-only interview, SSN or bank details
before an offer, high pay for simple work, crypto or gift cards). "check": something to look at
before you trust it (an early ID request, a sender who does not match, always-open wording); a
fact to check, never a reason to hide the job. Pure: it only reads the text and never follows
links or instructions inside it. Age or repost alone is never a sign, and the word "fraud" is
never used."""

import json
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple

from careeros_api.jobs.friction import friction
from careeros_api.jobs.poster import RULES_FILE
from careeros_api.jobs.text import MAX_TEXT, any_phrase

QUALITY_FILE = Path(__file__).resolve().parents[3] / "rules" / "quality.json"
QUOTE = 120
WINDOW = 300  # characters read each side of a match for an exception, so long text stays fast
# Cyrillic and Greek look-alike letters -> Latin, so "Telegram" with a Cyrillic a still matches.
# One letter to one letter, so a quote found in the folded text sits at the same place.
_FOLD = str.maketrans(
    "аеорсухіјѕԁԛԝАВЕКМНОРСТХІЈЅοαρτνκιΑΒΕΗΙΚΜΝΟΡΤΧΥΖ",
    "aeopcyxijsdqwABEKMHOPCTXIJSoaptvkiABEHIKMNOPTXYZ",
)

# A sentence: '.', '!' or '?' end it only when a space or the end follows ("$45.00/hr" and
# "t.me/x" stay whole).
_SENTENCE = re.compile(r"(?:[^\n.!?]|[.!?](?=\S))+[.!?]*")
_CLAUSE_MARK = re.compile("[,;:—]")
# Looked for just before a match, in the same clause.
_NEGATION = re.compile(r"\b(no|never|not|don'?t|won'?t|without|zero|waived)\b", re.I)
# "last 4 of SSN" is the calm ID check, not a full SSN.
_LAST4 = re.compile(r"\blast (?:4|four)(?: digits)?(?: of)?(?: your)?\s*$", re.I)
_AFTER_OFFER = re.compile(
    r"\bafter (an? |the |your )?(job )?offer|\bupon hire|\bafter (you are )?hired|\bfirst day"
    r"|\bonboarding|\bI-?9\b|\boffer letter",
    re.I,
)
_CONTACT = re.compile(
    r"\b(interview\w*|contact|reach|add (?:me|us|the)|text (?:me|us)|message (?:me|us|the)"
    r"|chat with|hiring manager|recruiter|onboard\w*|download|install|continue|next step|offer"
    r"|send|sent|@\w+)|https?://|\+\d",
    re.I,
)
_VENDOR = re.compile(
    r"\b(c2c|corp[- ]to[- ]corp|w-?2|1099|implementation partner|end client|prime vendor"
    r"|staffing|consult\w*|tier[- ]?1)\b",
    re.I,
)
_CLAIM = re.compile(
    r"\b(hiring manager|hr (?:manager|department|team|director)|human resources"
    r"|talent acquisition|recruiting (?:team|manager))\b",
    re.I,
)
# Free mailbox domains; tests add a made-up one instead of using real addresses.
FREE_MAIL = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "ymail.com",
        "yahoo.co.in",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "aol.com",
        "icloud.com",
        "me.com",
        "proton.me",
        "protonmail.com",
        "gmx.com",
        "mail.com",
        "yandex.com",
        "zoho.com",
        "rediffmail.com",
    }
)
_NAME_FILLER = frozenset({"the", "inc", "llc", "ltd", "corp", "fictional", "demo"})
_ENTRY_ROLE = re.compile(
    r"\b(data entry|typist|typing|virtual assistant|personal assistant"
    r"|package (?:handler|forwarding|inspector)|reship\w*|mystery shopper|envelope stuffing"
    r"|chat support|survey taker)\b",
    re.I,
)
_EASY = re.compile(
    r"\b(no (?:prior )?experience|no interview|without (?:an )?interview"
    r"|hired (?:immediately|on the spot|today)|instant hire)\b",
    re.I,
)
_PAY = re.compile(
    r"\$\s?(\d{2,3})(?:\.\d+)?\s*(?:/|per |an |a )\s*(?:hr|hour)\b"
    r"|\$\s?(\d[\d,]{3,})\s*(?:/|per |a )\s*week\b",
    re.I,
)


class _Signal(NamedTuple):
    code: str
    level: str
    reason: str
    pattern: re.Pattern[str] | None  # None: the pay rule, which reads the whole text
    skip: re.Pattern[str] | None = None  # an exception in the match's ';' clause
    needs_contact: bool = False  # the sentence must also ask you to get in touch
    # A word every match contains: a text without it is skipped in one quick pass, so a text full
    # of near misses ("paid paid paid …") never tries the slower pattern at each one.
    needs_word: re.Pattern[str] | None = None
    pay_limits: tuple[int, int] = (0, 0)  # the pay rule: least hourly and weekly pay that counts


def quality_flags(
    text: str,
    url: str = "",
    *,
    sender_email: str = "",
    company: str = "",
    free_mail: frozenset[str] = FREE_MAIL,
) -> list[dict[str, str]]:
    """[{code, level, reason, quote}], "high" first, one flag per signal. quote is the posting's
    exact words (<= 120 characters), or the link when the sign is the link itself. sender_email
    and company matter only for emails; a job board posting has no sender."""
    original = (text or "")[:MAX_TEXT]
    folded = original.translate(_FOLD)
    sentences = [s for m in _SENTENCE.finditer(folded) if (s := m.group().strip())]
    flags = [
        {"code": signal.code, "level": signal.level, "reason": signal.reason, "quote": quote}
        for signal in _signals()
        if (quote := _find(signal, folded, sentences, url or ""))
    ]
    if found := _sender(folded, sentences, sender_email or "", company or "", free_mail):
        flags.append(found)
    flags += [
        {"code": code, "level": "check", "reason": reason, "quote": _quote(sentence, start, end)}
        for code, reason, sentence, start, end in friction(sentences)
    ]
    for f in flags:  # show the exact words the poster wrote, look-alike letters included
        if (at := folded.find(f["quote"])) >= 0:
            f["quote"] = original[at : at + len(f["quote"])]
    return sorted(flags, key=lambda f: f["level"] != "high")


def _find(signal: _Signal, text: str, sentences: list[str], url: str) -> str | None:
    if signal.pattern is None:
        return _high_pay(text, sentences, *signal.pay_limits)
    if signal.needs_word is not None and not signal.needs_word.search(text):
        return None
    for s in sentences:
        m = next((m for m in signal.pattern.finditer(s) if _counts(s, m, signal.skip)), None)
        if m and (not signal.needs_contact or _CONTACT.search(s)):
            return _quote(s, m.start(), m.end())
    if signal.code == "chat_app" and signal.pattern.search(url):  # the apply link opens a chat app
        return url[:QUOTE]
    return None


def _quote(sentence: str, start: int, end: int) -> str:
    """An exact slice of the sentence, <= 120 characters, around the match."""
    if len(sentence) <= QUOTE:
        return sentence
    begin = max(0, min(start - 40, len(sentence) - QUOTE))
    stop = begin + QUOTE
    # Whole words only: move the edges in to the nearest space, never past the match itself.
    if begin > 0 and (cut := sentence.find(" ", begin, start)) >= 0:
        begin = cut + 1
    if stop < len(sentence) and (cut := sentence.rfind(" ", end, stop)) > 0:
        stop = cut
    return sentence[begin:stop].strip()


def _counts(s: str, m: re.Match[str], skip: re.Pattern[str] | None) -> bool:
    """A match counts unless a negation sits just before it in its own clause, or an exception
    sits in its ';' clause (read at most WINDOW characters each side)."""
    before = _CLAUSE_MARK.split(s[max(0, m.start() - 30) : m.start()])[-1]
    if _NEGATION.search(before) or _LAST4.search(before):
        return False
    if skip is None:
        return True
    floor = max(0, m.start() - WINDOW)
    begin = s.rfind(";", floor, m.start())
    end = s.find(";", m.end(), m.end() + WINDOW)
    clause = s[begin + 1 if begin >= 0 else floor : end if end >= 0 else m.end() + WINDOW]
    return not skip.search(clause)


def _high_pay(text: str, sentences: list[str], hourly_min: int, weekly_min: int) -> str | None:
    if not (_ENTRY_ROLE.search(text) and _EASY.search(text)):
        return None
    for s in sentences:
        for m in _PAY.finditer(s):
            hourly, weekly = m[1], m[2]
            if (hourly and int(hourly) >= hourly_min) or (
                weekly and int(weekly.replace(",", "")) >= weekly_min
            ):
                return _quote(s, m.start(), m.end())
    return None


def _sender(
    text: str, sentences: list[str], sender_email: str, company: str, free_mail: frozenset[str]
) -> dict[str, str] | None:
    """'Check' only: a hiring-manager or HR claim from a free mailbox or a domain unlike the
    company. Staffing vendors writing from such addresses are normal."""
    at = re.search(r"@([\w.-]+)", sender_email)
    domain = at[1].lower().strip(".") if at else ""
    claim = next(((s, m) for s in sentences if (m := _CLAIM.search(s))), None) if domain else None
    if not claim or _VENDOR.search(text):
        return None
    s, m = claim
    if domain in free_mail:
        reason = (
            "Says it is from a hiring manager or HR, but the email comes from a free address"
            f" ({domain})."
        )
    else:
        words = [w for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) >= 3]
        words = [w for w in words if w not in _NAME_FILLER]
        if not words or any(w in domain.replace("-", "") for w in words):
            return None
        reason = (
            f"Says it is from {company}, but the email domain ({domain}) does not match the"
            " company name."
        )
    return {
        "code": "sender_mismatch",
        "level": "check",
        "reason": reason,
        "quote": _quote(s, m.start(), m.end()),
    }


@cache  # the shipped file only, so one copy per process is safe
def evergreen_pattern() -> re.Pattern[str]:
    """Always-open wording ("talent pool"); also read by jobs/posting_notices.py."""
    return any_phrase(json.loads(RULES_FILE.read_text())["evergreen_phrases"])


@cache  # the shipped file only, so one copy per process is safe
def _signals() -> tuple[_Signal, ...]:
    """The rules of rules/quality.json (CO-ING-06), in file order."""
    found = []
    for r in json.loads(QUALITY_FILE.read_text())["rules"]:
        if r["code"] == "ghost_evergreen":
            pattern: re.Pattern[str] | None = evergreen_pattern()
        else:
            pattern = re.compile(r["pattern"], re.I) if "pattern" in r else None
        found.append(
            _Signal(
                r["code"],
                r["level"],
                r["reason"],
                pattern,
                re.compile(r["skip"], re.I) if "skip" in r else None,
                r.get("needs_contact", False),
                re.compile(r["needs_word"], re.I) if "needs_word" in r else None,
                (r.get("min_hourly", 0), r.get("min_weekly", 0)),
            )
        )
    return tuple(found)

"""CO-INT-10: a pasted take-home task read for scam signs before the person spends time on it.

Reuses the posting scam-shield rules (jobs/quality.py: fees, cheques, chat apps, SSN or bank asks,
gift cards, unpaid long tasks, costs you pay) and adds small bounded rules for tasks: passwords,
buying or installing things, personal email, programs to run, real production work, huge scope.
Pure: it never follows a link or an instruction in the text, and it only warns."""

import re
from typing import Literal, NamedTuple

from careeros_api.interviews.schemas import TaskCheckOut, TaskCheckSignal
from careeros_api.jobs.friction import _PAID
from careeros_api.jobs.quality import _FOLD, _SENTENCE, _counts, _quote, quality_flags

MAX_TASK = 20_000
# The posting rules that make sense for a task; the rest are about job posts and senders.
_FROM_POSTING = frozenset(
    {
        "asks_fee",
        "equipment_cheque",
        "chat_app",
        "asks_ssn_or_bank",
        "crypto_or_gift_cards",
        "early_id_request",
        "long_unpaid_task",
        "you_pay_costs",
    }
)


_ASKED_WORDS = (
    r"passwords?|passcode|logins?|api keys?|ssh keys?|secret keys?|private keys?"
    r"|access tokens?|2fa code|otp|verification code|credentials"
)
# Words after the secret that make it a screen or a rule, not an ask.
_NOT_ASKED = (
    r"field|input|box|label|form|page|screen|reset|hash\w*|policy|link|twice|again|rules?"
    r"|strength|manager|validation"
)


class _Rule(NamedTuple):
    code: str
    high: bool
    text: str
    pattern: re.Pattern[str]
    unless_paid: bool = False


_RULES = (
    _Rule(
        "asks_credentials",
        True,
        "Asks for a password, key or login. A real task never needs your accounts.",
        re.compile(
            r"\b(?:share|send|give|provide|email|enter|tell us)\s+(?:"
            r"(?:(?:us|me)\s+(?:your|the)|your)\s+(?:[\w-]+\s+){0,2}(?:@)"
            r"|(?:us|me)\s+credentials|credentials\s+for\s+your)\b"
            r"(?!\s+(?:@@))"
            r"|\bwhat(?:'s|\s+is)\s+your\s+(?:[\w-]+\s+){0,2}(?:@)\b(?!\s+(?:@@))"
            r"".replace("@@", _NOT_ASKED).replace("@", _ASKED_WORDS),
            re.I,
        ),
    ),
    _Rule(
        "asks_fee",
        True,
        "Asks you to pay a fee or cost to start the task. Real employers do not charge you.",
        re.compile(
            r"(?:^|\b(?:please|must|to)\s+|\byou(?:\s+(?:will|must|need to|have to))?\s+)"
            r"pay\s+(?:(?:a|the|an)\s+)?(?:\$\s?\d[\d,]*\s+)?(?:[\w-]+\s+){0,3}fees?\b"
            r"|(?:^|\b(?:please|must|to)\s+|\byou(?:\s+(?:will|must|need to|have to))?\s+)"
            r"pay\s+\$\s?\d[\d,]*\s+(?:for|to)\b"
            r"|\bpayments?\s+of\s+\$\s?\d[\d,]*\s+(?:is|are)\s+(?:required|needed)\b",
            re.I,
        ),
    ),
    _Rule(
        "asks_purchase_or_install",
        False,
        "Asks you to buy something or install their program first. A real task costs you nothing.",
        re.compile(
            r"\b(?:buy|purchase|subscribe to|pay for)\b[^.]{0,40}"
            r"\b(?:licen[cs]e|software|tool|course|subscription|account|laptop)\b"
            r"|\binstall\s+(?:our|their|this|the attached|the following)\b",
            re.I,
        ),
    ),
    _Rule(
        "personal_email",
        False,
        "Asks you to send the work to a personal email address, not a company one.",
        re.compile(
            r"\b(?:send|email|submit|forward)\b[^.]{0,60}\b(?:personal|private)\s+"
            r"(?:e-?mail|address|account|inbox)\b"
            r"|\b[\w.+-]{1,40}@(?:gmail|yahoo|hotmail|outlook|aol|proton|protonmail)\.\w{2,10}\b",
            re.I,
        ),
    ),
    _Rule(
        "file_download",
        False,
        "Asks you to download and run a program or file. Open nothing you do not trust.",
        re.compile(
            r"\.(?:exe|msi|dmg|bat|scr|apk)\b"
            r"|\b(?:run|open)\s+(?:the |this )?(?:attached |downloaded )?"
            r"(?:file|installer|executable|script)\b",
            re.I,
        ),
    ),
    _Rule(
        "production_work",
        False,
        "Looks like real work on their live product. A fair task is a made-up exercise.",
        re.compile(
            r"\b(?:live|real|actual)\s+production\b"
            r"|\bproduction[- ](?:bug|code|system|issue|site|database|app)\b"
            r"|\b(?:fix|ship|deploy|push|merge)\b[^.]{0,40}\b(?:live|production)\b"
            r"|\breal (?:customer|client)\s+(?:project|work|data)\b"
            r"|\bcurrent (?:client )?project\b",
            re.I,
        ),
        unless_paid=True,
    ),
    _Rule(
        "huge_scope",
        False,
        "A very large job for a task. Days of work is too much to give away.",
        re.compile(
            r"\b(?:complete|entire|full|whole|production[- ]ready)\s+"
            r"(?:platform|application|app|website|system|product|backend|front-?end)\b"
            r"|\b(?:takes?|requires?|about|around|roughly)\s+"
            r"(?:\d{1,2}(?:\s*(?:-|to)\s*\d{1,2})?|several|a few|a couple of)\s+(?:days?|weeks?)\b"
            r"|\b(?:[2-9]|\d{2})\+?[- ]day\s+(?:project|task|assignment)\b",
            re.I,
        ),
        unless_paid=True,
    ),
)

LINES = {
    "fine": "No warning signs found in this task. Still read it with care.",
    "check": "A few things to check before you spend time on this task.",
    "careful": "Be careful: this task shows signs of a scam. Do not spend time or share anything.",
}


def check(text: str) -> TaskCheckOut:
    """Verdict "careful" for a scam sign, "check" for a softer one, "fine" for none."""
    original = (text or "")[:MAX_TASK]
    signals: list[tuple[bool, TaskCheckSignal]] = [
        (f["level"] == "high", TaskCheckSignal(code=f["code"], text=f["reason"], quote=f["quote"]))
        for f in quality_flags(original)
        if f["code"] in _FROM_POSTING
    ]
    folded = original.translate(_FOLD)
    sentences = [s for m in _SENTENCE.finditer(folded) if (s := m.group().strip())]
    seen = {sig.code for _, sig in signals}
    for rule in _RULES:
        for s in sentences:
            m = next((m for m in rule.pattern.finditer(s) if _counts(s, m, None)), None)
            if m and not (rule.unless_paid and _PAID.search(s)):
                if any(code == rule.code for code in seen):
                    break
                quote = _quote(s, m.start(), m.end())
                signals.append(
                    (rule.high, TaskCheckSignal(code=rule.code, text=rule.text, quote=quote))
                )
                break
    signals.sort(key=lambda pair: not pair[0])
    verdict: Literal["fine", "check", "careful"] = (
        "careful" if any(high for high, _ in signals) else "check" if signals else "fine"
    )
    return TaskCheckOut(verdict=verdict, line=LINES[verdict], signals=[s for _, s in signals])

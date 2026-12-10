"""Numbers CareerOS never keeps: Social Security numbers, ITINs, bank routing numbers, full EINs,
bank account numbers, USCIS A-numbers and USCIS receipt numbers. A field holding one is refused
with a plain message that never repeats it.

Tuned so ordinary text passes: an SSN must be written 3-2-4 with dashes or spaces; a routing
number needs a bank word (routing, ABA, transit, bank, ACH, wire...) just before it and must pass
the ABA checksum, because about 1 in 30 ordinary 9-digit requisition numbers passes the checksum
alone; an account number needs the word "account" (or acct, a/c) right before it. An A-number is
a capital A and 8 or 9 digits (A123-456-789); a receipt number is a USCIS office code and 10 digits
(EAC2190012345). Passport and visa numbers have no reliable shape, so they are not looked for.

redact() is for text sent to an AI model (CO-MAIL-13): the same numbers, plus card numbers, one-time
codes, passwords, birth dates and passport numbers, become tags such as [SSN] and [CODE].
"""

import re
from functools import partial
from typing import Annotated, Any

from pydantic import AfterValidator

_SSN = re.compile(r"(?<![\d-])(\d{3})[- ](\d{2})[- ](\d{4})(?![\d-])")
_ROUTING = re.compile(
    r"\b(?:routing|aba|rtn|transit|bank|ach|wire|swift)\b[^\d\n]{0,20}"
    r"(?<![\d-])(?P<v>\d{9})(?![\d-])",
    re.IGNORECASE,
)
_EIN = re.compile(r"(?<![\d-])\d{2}-\d{7}(?![\d-])")
_ACCOUNT = re.compile(
    r"\b(?:account|acct|a/c)\b\.?\s{0,3}(?:no\.?|number|num|#)?\s{0,3}[:#]?\s{0,3}"
    r"(?P<v>\d[\d -]{4,20}\d)",
    re.IGNORECASE,
)
_A_NUMBER = re.compile(r"(?<![A-Za-z0-9])A[- ]?\d{3}[- ]?\d{3}[- ]?\d{2,3}(?!\d)")
_RECEIPT = re.compile(r"\b(?:EAC|WAC|LIN|SRC|NBC|MSC|IOE|YSC)\d{10}\b", re.IGNORECASE)
_SSN_LABELLED = re.compile(
    r"\b(?:ssn|social security(?: number| no\.?)?|itin)\b[^\d\n]{0,20}"
    r"(?<!\d)(?P<v>\d{3}[-. ]?\d{2}[-. ]?\d{4})(?!\d)",
    re.IGNORECASE,
)
_CARD = re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])")
_CODE = re.compile(
    r"\b(?:(?:verification|security|confirmation|one[- ]time|login|access|sign[- ]in)\s+code"
    r"|passcode|otp|pin|code(?=\s{0,3}(?:is\b|:)))"
    r"\s{0,3}(?:is\b|:|#|=)?\s{0,3}(?P<v>\d{4,8})(?!\d)",
    re.IGNORECASE,
)
# A password may hold spaces, so the rest of the line goes; a digit passcode is already [CODE].
_PASSWORD = re.compile(
    r"\b(?:passwords?|passwd|pwd|passcode|passphrase)\b\s{0,3}(?:is\b|:|=)\s{0,3}"
    r"(?P<v>(?!\[[A-Z-]+\])\S(?:[^\n]*\S)?)",
    re.IGNORECASE,
)
_DOB = re.compile(
    r"\b(?:dob|date of birth|birth ?date|born(?: on)?)\b[\s:.,-]{0,5}"
    r"(?P<v>\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}"
    r"|[a-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2} [a-z]{3,9},? \d{4})",
    re.IGNORECASE,
)
_PASSPORT = re.compile(
    r"\bpassport\b\s{0,3}(?:no\.?|number|num|#)?\s{0,3}[:#]?\s{0,3}"
    r"(?P<v>(?=[a-z]*\d)[a-z0-9]{6,9})\b",
    re.IGNORECASE,
)
# First two digits a US routing number may start with (Federal Reserve districts and thrifts).
_ROUTING_PREFIX = {*range(0, 13), *range(21, 33), *range(61, 73), 80}
# ITIN middle groups (IRS): 50-65, 70-88, 90-92, 94-99.
_ITIN_GROUPS = {*range(50, 66), *range(70, 89), 90, 91, 92, *range(94, 100)}


def _routing(digits: str) -> bool:
    d = [int(c) for c in digits]
    checksum = 3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])
    return checksum % 10 == 0 and int(digits[:2]) in _ROUTING_PREFIX


def find(text: str) -> str | None:
    """The kind of number found, in words, or None."""
    for area, group, serial in _SSN.findall(text):
        if area.startswith("9"):
            if int(group) in _ITIN_GROUPS:
                return "an ITIN"
        elif area not in ("000", "666") and group != "00" and serial != "0000":
            return "a Social Security number"
    if any(_routing(m) for m in _ROUTING.findall(text)):
        return "a bank routing number"
    if _EIN.search(text):
        return "a full EIN"
    if _ACCOUNT.search(text):
        return "a bank account number"
    if _A_NUMBER.search(text):
        return "an A-number"
    if _RECEIPT.search(text):
        return "a USCIS receipt number"
    return None


# Masking costs little, so the routing number needs only its bank word here, not the checksum.
_MASKS = (
    (_SSN, "[SSN]"),
    (_SSN_LABELLED, "[SSN]"),
    (_A_NUMBER, "[A-NUMBER]"),
    (_RECEIPT, "[RECEIPT]"),
    (_ROUTING, "[ROUTING]"),
    (_EIN, "[EIN]"),
    (_ACCOUNT, "[ACCOUNT]"),
    (_CARD, "[CARD]"),
    (_CODE, "[CODE]"),
    (_PASSWORD, "[PASSWORD]"),
    (_DOB, "[DOB]"),
    (_PASSPORT, "[PASSPORT]"),
)


def _luhn(number: str) -> bool:
    """The card number checksum: every second digit from the right is doubled."""
    digits = [int(c) for c in reversed(number) if c.isdigit()]
    doubled = [d if i % 2 == 0 else d * 2 - 9 * (d > 4) for i, d in enumerate(digits)]
    return sum(doubled) % 10 == 0


def _mask(m: re.Match[str], tag: str) -> str:
    if tag == "[CARD]" and not _luhn(m.group(0)):
        return m.group(0)
    if "v" not in m.re.groupindex:
        return tag
    start, end = m.span("v")
    return m.string[m.start() : start] + tag + m.string[end : m.end()]


def redact(text: str) -> str:
    """Text for an AI model: each secret becomes a tag, the words around it stay (CO-MAIL-13)."""
    for pattern, tag in _MASKS:
        text = pattern.sub(partial(_mask, tag=tag), text)
    return text


def refuse_sensitive(value: Any) -> Any:
    """For text fields: a pydantic validator that names the kind of number, never the number."""
    for text in value if isinstance(value, list) else [value]:
        kind = find(text) if isinstance(text, str) else None
        if kind:
            hint = (
                " If it is not, write it without dashes."
                if "Social" in kind or "ITIN" in kind
                else ""
            )
            raise ValueError(
                f"This looks like {kind}. CareerOS never keeps these numbers;"
                f" please remove it.{hint}"
            )
    return value


NoSensitive = AfterValidator(refuse_sensitive)
"""Add to Annotated[...] on any free-text field a person types."""

SafeText = Annotated[str, NoSensitive]

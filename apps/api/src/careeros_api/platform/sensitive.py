"""Numbers CareerOS never keeps: Social Security numbers, ITINs, bank routing numbers, full EINs and
bank account numbers. A field holding one is refused with a plain message that never repeats it.

Tuned so ordinary text passes: an SSN must be written 3-2-4 with dashes or spaces (9 loose digits
are too often an order or reference number), a routing number must pass the ABA checksum, and an
account number needs the word "account" (or acct, a/c) right before it. Passport and visa numbers
have no reliable shape, so they are not looked for.
"""

import re
from typing import Annotated, Any

from pydantic import AfterValidator

_SSN = re.compile(r"(?<![\d-])(\d{3})[- ](\d{2})[- ](\d{4})(?![\d-])")
_NINE = re.compile(r"(?<![\d-])\d{9}(?![\d-])")
_EIN = re.compile(r"(?<![\d-])\d{2}-\d{7}(?![\d-])")
_ACCOUNT = re.compile(
    r"\b(?:account|acct|a/c)\b\.?\s{0,3}(?:no\.?|number|num|#)?\s{0,3}[:#]?\s{0,3}\d[\d -]{4,20}\d",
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
    if any(_routing(m) for m in _NINE.findall(text)):
        return "a bank routing number"
    if _EIN.search(text):
        return "a full EIN"
    if _ACCOUNT.search(text):
        return "a bank account number"
    return None


def refuse_sensitive(value: Any) -> Any:
    """For text fields: a pydantic validator that names the kind of number, never the number."""
    for text in value if isinstance(value, list) else [value]:
        kind = find(text) if isinstance(text, str) else None
        if kind:
            raise ValueError(
                f"This looks like {kind}. CareerOS never keeps these numbers; please remove it."
            )
    return value


NoSensitive = AfterValidator(refuse_sensitive)
"""Add to Annotated[...] on any free-text field a person types."""

SafeText = Annotated[str, NoSensitive]

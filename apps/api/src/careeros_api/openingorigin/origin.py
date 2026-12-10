"""Which vendor copy of one opening is likely closest to the client. Pure rules, no AI.

Three signals, each naming one copy or nobody (a tie or too little data):
- arrival: the copy that arrived clearly first (a vendor nearer the client hears of the job sooner);
- text: the copy with the most lines that other copies repeat (a later copy drops or adds lines, so
  the one the others were copied from holds the most of what they share);
- rate: per tax term, the highest stated hourly rate (each vendor layer keeps a cut). W2 and C2C are
  different money, so they are never compared.
A copy is named only when at least two signals name it and none names another. Otherwise: no clear
first copy. It stays a guess: mail can arrive late, and vendors also copy from job boards.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from careeros_api.openingorigin.schemas import (
    OpeningOriginCopyOut,
    OpeningOriginOut,
    OpeningOriginRateOut,
    OpeningOriginTerm,
)

NOTE = (
    "A guess, never a fact: mail can arrive late, and vendors also copy from job boards. A highest"
    " rate seen is not the client's bill rate, which is likely higher."
)
ARRIVAL_GAP = timedelta(minutes=15)  # mail can be minutes late; closer arrivals are a tie
_MAX_TEXT = 20_000  # a mail body is read up to here, so a hostile body stays fast
_MIN_WORDS = 3  # "Hi Ravi," or "Thanks" is not a line worth comparing
_PARTS = re.compile(r"[\n|•]")
_WORD_GAPS = re.compile(r"[^\w$]+")
_TERM_NAMES = {"w2": "W2", "c2c": "C2C", "1099": "1099"}


@dataclass(frozen=True)
class VendorCopy:
    """One vendor's mail of the opening. text is None when it cannot be read (another member's)."""

    job_id: UUID
    vendor: str | None
    arrived_at: datetime
    text: str | None
    rate: Decimal | None  # hourly, as stated
    currency: str | None
    term: OpeningOriginTerm | None  # None unless the copy states exactly one tax term


def likely_first(copies: list[VendorCopy]) -> OpeningOriginOut:
    if len(copies) < 2:
        return OpeningOriginOut(
            copies=len(copies), likely_first=None, reasons=[], highest_rates=[], note=NOTE
        )
    votes: list[tuple[int, str]] = []
    for signal in (_arrival(copies), _text(copies)):
        if signal:
            votes.append(signal)
    highest = []
    for (term, currency), stated in _by_term(copies).items():
        top = max(copies[i].rate or 0 for i in stated)
        tops = [i for i in stated if copies[i].rate == top]
        highest.append(_rate_out(copies[tops[0]], term))
        if len(stated) >= 2 and len(tops) == 1:
            money = f"${top}" if currency == "USD" else f"{top} {currency}"
            votes.append((tops[0], f"highest rate seen: {money}/hr {_TERM_NAMES[term]}"))
    named = {i for i, _ in votes}
    first = named.pop() if len(votes) >= 2 and len(named) == 1 else None
    return OpeningOriginOut(
        copies=len(copies),
        likely_first=None if first is None else _copy_out(copies[first]),
        reasons=[] if first is None else [reason for _, reason in votes],
        highest_rates=highest,
        note=NOTE,
    )


def _arrival(copies: list[VendorCopy]) -> tuple[int, str] | None:
    order = sorted(range(len(copies)), key=lambda i: copies[i].arrived_at)
    first, second = order[0], order[1]
    if copies[second].arrived_at - copies[first].arrived_at < ARRIVAL_GAP:
        return None
    return first, "arrived first"


def _text(copies: list[VendorCopy]) -> tuple[int, str] | None:
    lines = {i: _lines(c.text) for i, c in enumerate(copies) if c.text}
    seen = Counter(line for found in lines.values() for line in found)
    scores = {i: sum(seen[line] >= 2 for line in found) for i, found in lines.items()}
    if len(scores) < 2:
        return None
    best = max(scores.values())
    tops = [i for i, score in scores.items() if score == best]
    if best == 0 or len(tops) > 1:
        return None
    return tops[0], f"most complete text: {best} lines other copies repeat"


def _lines(text: str) -> set[str]:
    found = set()
    for part in _PARTS.split(text[:_MAX_TEXT]):
        words = _WORD_GAPS.sub(" ", part.casefold()).split()
        if len(words) >= _MIN_WORDS:
            found.add(" ".join(words))
    return found


def _by_term(copies: list[VendorCopy]) -> dict[tuple[OpeningOriginTerm, str], list[int]]:
    groups: dict[tuple[OpeningOriginTerm, str], list[int]] = {}
    for i, c in enumerate(copies):
        if c.rate and c.term and c.currency:
            groups.setdefault((c.term, c.currency), []).append(i)
    return groups


def _rate_out(c: VendorCopy, term: OpeningOriginTerm) -> OpeningOriginRateOut:
    return OpeningOriginRateOut(
        tax_term=term, amount=str(c.rate), currency=c.currency or "", vendor=c.vendor
    )


def _copy_out(c: VendorCopy) -> OpeningOriginCopyOut:
    return OpeningOriginCopyOut(job_id=c.job_id, vendor=c.vendor, arrived_at=c.arrived_at)

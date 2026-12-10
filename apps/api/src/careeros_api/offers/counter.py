"""CO-OFR-06: a counter-offer draft from the person's own numbers, by rules (no AI).

The ask: the person's own number when they give one; else their floor when the offer is below
it; else 5% above the offer (a modest, common step), rounded up to a whole dollar. Reasons come only
from stories the person confirmed. The text never mentions another offer: the person may not have
one, and a made-up competing offer is a lie. The walk-away line is private and never in the text.
Nothing is sent: the person copies the text.
"""

import math
import re
from decimal import Decimal
from typing import Any

from careeros_api.evidence.schemas import EvidenceOut
from careeros_api.evidence.service import names_skill
from careeros_api.offers.rates import convert
from careeros_api.offers.schemas import CounterDraftOut, OfferOut, RateConvertIn
from careeros_api.platform.errors import AppError

STEP = Decimal("1.05")
MAX_REASONS = 2
_FLOOR_FOR = {"c2c": "c2c", "1099": "1099", "w2": "w2", "salary": "full_time"}
_TERM = {"c2c": "C2C", "w2": "W2", "1099": "1099", "salary": "salary"}
_FIRST = re.compile(r"(?<=[.!?])\s")


class AskNotHigherError(AppError):
    status = 422
    code = "ask_not_higher"
    message = "A counter-offer asks for more than the offer. Type a higher number."


def _round_up(amount: Decimal, period: str) -> Decimal:
    unit = Decimal(1000) if period == "year" else Decimal(1)
    return Decimal(math.ceil(amount / unit)) * unit


def _money(amount: Decimal, period: str) -> str:
    whole = amount == amount.to_integral_value()
    number = f"{amount:,.0f}" if whole else f"{amount:,.2f}"
    return f"${number}/{'yr' if period == 'year' else 'hr'}"


def floor_for(offer: OfferOut, floors: dict[str, Any]) -> tuple[Decimal | None, bool]:
    """(the floor in the offer's own terms, worked out from another tax term?). The converter
    works per hour, so only an hourly offer gets a floor worked out from another hourly floor;
    a yearly offer uses a yearly floor of its own term or none (never a guess)."""
    period = offer.rate_period
    same = floors.get(_FLOOR_FOR[offer.tax_term])
    if isinstance(same, dict) and same.get("currency") == "USD" and same.get("period") == period:
        return Decimal(str(same["amount"])), False
    if period != "hour":
        return None, False
    for term in ("c2c", "w2", "1099"):
        other = floors.get(term)
        if term == offer.tax_term or not isinstance(other, dict):
            continue
        if other.get("currency") != "USD" or other.get("period") != "hour":
            continue
        amount = Decimal(str(other["amount"]))
        case = convert(RateConvertIn(amount=amount, from_tax_type=term)).cases[0]
        worked = next((e.amount for e in case.equivalents if e.tax_type == offer.tax_term), None)
        if worked is not None:
            return worked, True
    return None, False


def _first(text: str | None) -> str | None:
    return _FIRST.split(text.strip(), maxsplit=1)[0] if text and text.strip() else None


def reasons(items: list[EvidenceOut], job_text: str | None) -> list[str]:
    """Up to two confirmed stories, those naming most of the job's skills first."""
    picked = []
    for item in items:
        if not item.verified:
            continue
        hits = sum(names_skill(s, job_text) for s in item.skills) if job_text else 0
        line = " ".join(p for p in (_first(item.action or item.built), _first(item.result)) if p)
        if line:
            picked.append((hits, line))
    picked.sort(key=lambda p: -p[0])  # stable: newest first among equals
    return [line for _, line in picked[:MAX_REASONS]]


def draft(
    offer: OfferOut,
    floors: dict[str, Any],
    stories: list[EvidenceOut],
    job_title: str | None,
    job_text: str | None,
    ask: Decimal | None,
) -> CounterDraftOut:
    period = offer.rate_period
    floor, worked_out = floor_for(offer, floors)
    if ask is not None and ask <= offer.rate_amount:
        raise AskNotHigherError
    if ask is None:
        base = (
            floor if floor is not None and offer.rate_amount < floor else offer.rate_amount * STEP
        )
        ask = _round_up(base, period)
    why = reasons(stories, job_text)
    term = _TERM[offer.tax_term]
    asked = f"{_money(ask, period)} {term}"
    role = job_title or "this role"
    where = f" at {offer.end_client}" if offer.end_client else ""
    lines = [
        "Hello,",
        "",
        f"Thank you for the offer for {role}{where}. I am glad to move forward.",
        "",
        f"For this role I am asking for {asked}.",
    ]
    if why:
        lines += ["", "Here is what I bring:", *(f"- {w}" for w in why)]
    lines += ["", f"Can we agree on {asked}?", "", "Thank you,"]
    walk_away = (
        f"Private: your lowest is {_money(floor, period)} {term}. Keep this number to yourself."
        if floor is not None
        else None
    )
    return CounterDraftOut(
        ask=ask,
        tax_term=offer.tax_term,
        period=period,
        floor=floor,
        floor_worked_out=worked_out,
        reasons=why,
        text="\n".join(lines),
        walk_away=walk_away,
    )

"""Compare C2C, 1099, W2 hourly and salary as a yearly value in salary dollars.

The value is the salary that would leave you in the same place. Example (2026 defaults): a
$130,000 salary is worth $143,332 with the employer's health and 4% match; $75/h C2C over 1,744
paid hours is worth $117,877 after business costs, the employer half of self-employment tax and
the cost of waiting for invoices. Bench weeks (unpaid weeks between contracts) move the answer
most, so every answer is a range over 0, 4 and 8 of them. Numbers live in
rules/rate_assumptions.json with their sources. Not tax advice: no income tax, state tax or
S-corp split.
"""

import json
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path
from typing import Any

from careeros_api.offers.schemas import (
    AssumptionOut,
    BenchCase,
    Equivalent,
    RateAssumptions,
    RateConvertIn,
    RateConvertOut,
    TaxType,
)
from careeros_api.platform.errors import AppError

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "rate_assumptions.json"
BENCH_WEEKS = (0, 4, 8)
TAX_TYPES: tuple[TaxType, ...] = ("c2c", "1099", "w2", "salary")
NOTE = (
    "An estimate, not tax advice. It leaves out income tax, state tax, an S-corp salary split and "
    "W2 pay from another job in the same year; ask your accountant. Every number above can be "
    "changed."
)
_CENT, _DOLLAR, _ZERO = Decimal("0.01"), Decimal("1"), Decimal(0)
_SEARCH_LIMIT = Decimal(10_000_000)
# Below this many paid hours a year the comparison means nothing (and at 0 it divides by zero).
MIN_PAID_HOURS = 200
_NO_RATE = "Worth less than nothing after costs, so no rate matches it."


class FieldError(AppError):
    """Same body as a request validation error, for rules that need more than one field."""

    status = 422
    code = "validation_failed"
    message = "Some fields are not valid."

    def __init__(self, loc: list[str], msg: str) -> None:
        super().__init__(fields=[{"loc": loc, "msg": msg}])


def check_hours(a: dict[str, Decimal], loc: list[str]) -> None:
    """With enough paid hours every value rises with the rate, so break_even's search is sound."""
    if paid_hours(max(BENCH_WEEKS), a) < MIN_PAID_HOURS:
        raise FieldError(
            loc,
            f"Hours a year after days off and {max(BENCH_WEEKS)} bench weeks"
            f" must be at least {MIN_PAID_HOURS}.",
        )


@cache
def _rules() -> dict[str, Any]:
    rules: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return rules


def settle(wanted: RateAssumptions) -> dict[str, Decimal]:
    """The constants plus each default, replaced by the user's value where they sent one."""
    rules = _rules()
    values = {
        name: Decimal(str(item["value"]))
        for name, item in (rules["constants"] | rules["defaults"]).items()
    }
    return values | wanted.model_dump(exclude_none=True)


def paid_hours(bench_weeks: int, a: dict[str, Decimal]) -> Decimal:
    """A contractor is paid only for hours worked: no paid holidays, leave or bench."""
    week = a["hours_per_week"]
    days_off = a["holidays"] + a["vacation"] + a["sick_used"]
    return 52 * week - days_off * 8 - bench_weeks * week


def se_tax(profit: Decimal, a: dict[str, Decimal]) -> Decimal:
    """Self-employment tax, the IRS way: on 92.35% of profit; Social Security up to the base."""
    base = a["se_share"] * max(profit, _ZERO)
    return a["ss_rate"] * min(base, a["ss_wage_base"]) + a["medicare_rate"] * base


def yearly_value(amount: Decimal, tax_type: TaxType, bench: int, a: dict[str, Decimal]) -> Decimal:
    if tax_type == "salary":
        return amount * (1 + a["match_pct"]) + a["employer_health"]
    revenue = amount * paid_hours(bench, a)
    if tax_type == "w2":
        return revenue * (1 + a["w2_match_pct"]) + a["w2_health_value"]
    profit = revenue - a["business_costs"]
    # Work is done on average 15 days before a month-end invoice, approved in 5 days, paid net-N;
    # a salary arrives about 7 days after the work.
    delay = 15 + 5 + a["net_days"] - 7
    waiting = revenue * delay / 365 * a["interest_rate"]
    return profit - se_tax(profit, a) / 2 - waiting


def break_even(
    value: Decimal, tax_type: TaxType, bench: int, a: dict[str, Decimal]
) -> Decimal | None:
    """The rate (salary: the yearly pay) of tax_type that is worth `value`; None when no positive
    pay is worth that much (a value below nothing, or past the search limit)."""
    if value <= 0:
        return None
    if tax_type == "salary":
        pay = (value - a["employer_health"]) / (1 + a["match_pct"])
        return pay.quantize(_DOLLAR, ROUND_HALF_UP) if pay > 0 else None
    if tax_type == "w2":
        rate = (value - a["w2_health_value"]) / (paid_hours(bench, a) * (1 + a["w2_match_pct"]))
        return rate.quantize(_CENT, ROUND_HALF_UP) if rate > 0 else None
    # Self-employed value rises with the rate but is not a straight line (the wage base cap).
    low, high = _ZERO, Decimal(1000)
    while yearly_value(high, tax_type, bench, a) < value:
        if high >= _SEARCH_LIMIT:
            return None
        high *= 2
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (
            (middle, high) if yearly_value(middle, tax_type, bench, a) < value else (low, middle)
        )
    return high.quantize(_CENT, ROUND_HALF_UP)


def convert(body: RateConvertIn) -> RateConvertOut:
    a = settle(body.assumptions)
    check_hours(a, ["body", "assumptions", "hours_per_week"])
    cases = []
    for bench in BENCH_WEEKS:
        value = yearly_value(body.amount, body.from_tax_type, bench, a)
        cases.append(
            BenchCase(
                bench_weeks=bench,
                paid_hours=paid_hours(bench, a).quantize(_CENT, ROUND_HALF_UP),
                yearly_value=value.quantize(_DOLLAR, ROUND_HALF_UP),
                equivalents=[
                    Equivalent(
                        tax_type=other,
                        amount=amount,
                        note=None if amount is not None else _NO_RATE,
                        period="year" if other == "salary" else "hour",
                    )
                    for other in TAX_TYPES
                    if other != body.from_tax_type
                    for amount in [break_even(value, other, bench, a)]
                ],
            )
        )
    rules = _rules()
    assumptions = [
        AssumptionOut(
            name=name,
            value=a[name],
            editable=group == "defaults",
            **{k: item[k] for k in ("label", "source_url", "checked_on")},
        )
        for group in ("defaults", "constants")
        for name, item in rules[group].items()
    ]
    return RateConvertOut(
        from_tax_type=body.from_tax_type,
        amount=body.amount,
        cases=cases,
        assumptions=assumptions,
        note=NOTE,
    )

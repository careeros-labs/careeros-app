"""The deal a posting states: pay, tax terms, who posts it and for which client.

It imports nothing from applications, so applications can show the deal without an import loop
(jobs.schemas imports applications)."""

from collections.abc import Collection
from typing import Any, Literal, get_args

from pydantic import BaseModel

TaxTerm = Literal["w2", "c2c", "1099", "w2_only", "no_c2c", "corp_to_corp_ok"]
PayPeriod = Literal["hour", "day", "week", "month", "year", "unknown"]

# Who posted the job, as the channel split counts it: any kind of staffing go-between.
STAFFING_KINDS = ["staffing_agency", "prime_vendor", "implementation_partner", "consulting"]


class Money(BaseModel):
    amount: str
    currency: str
    period: PayPeriod


class PayOut(BaseModel):
    min: Money | None
    max: Money | None
    quote: str | None


def value_of(stored: Any) -> Any:
    """Stored facts say {"value": "unknown"} when there is no proof; the API says null."""
    if not isinstance(stored, dict):
        return None
    value = stored.get("value")
    return None if value == "unknown" else value


def fact_of(stored: Any) -> dict[str, Any]:
    value = value_of(stored)
    if value is None or not isinstance(stored, dict):
        return {}
    return {
        "value": value,
        "quote": stored.get("quote"),
        "source": stored.get("source"),
        "confidence": stored.get("confidence"),
    }


def list_fact(stored: Any, allowed: Collection[str]) -> dict[str, Any]:
    fact = fact_of(stored)
    if not fact:
        return {}
    values = fact["value"] if isinstance(fact["value"], list) else [fact["value"]]
    known = [v for v in values if v in allowed]
    return {**fact, "value": known} if known else {}


def pay_out(stored: Any) -> PayOut | None:
    value = value_of(stored)
    if not isinstance(value, dict) or not isinstance(stored, dict):
        return None
    currency = value.get("currency") or "unknown"
    period = _PERIODS.get(str(value.get("period")), "unknown")

    def money(amount: Any) -> Money | None:
        return Money(amount=str(amount), currency=currency, period=period) if amount else None

    return PayOut(
        min=money(value.get("min")), max=money(value.get("max")), quote=stored.get("quote")
    )


_PERIODS: dict[str, PayPeriod] = {p: p for p in get_args(PayPeriod)}


def deal_facts(facts: dict[str, Any], company_name: str | None) -> dict[str, Any]:
    """Pay, tax terms, the vendor (the company, when a staffing go-between posts it) and the end
    client, as the posting states them; empty when it states nothing."""
    staffing = value_of(facts.get("poster_kind")) in STAFFING_KINDS
    end_client = value_of(facts.get("end_client"))
    return {
        "pay": pay_out(facts.get("pay")),
        "tax_terms": list_fact(facts.get("tax_terms"), get_args(TaxTerm)).get("value", []),
        "vendor_name": company_name if staffing else None,
        "end_client": end_client if isinstance(end_client, str) else None,
    }

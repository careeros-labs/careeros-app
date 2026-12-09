"""The rate converter, checked against the worked examples in the book's offers research note
(2026 numbers, default assumptions: 1,744 paid contract hours a year)."""

from decimal import Decimal
from typing import Any

import pytest

from careeros_api.offers import rates
from careeros_api.offers.schemas import BenchCase, RateAssumptions, RateConvertIn, RateConvertOut
from tests.conftest import World
from tests.support.client import signed_in_client

DEFAULTS = rates.settle(RateAssumptions())


def convert(amount: str, from_tax_type: str, **assumptions: Any) -> RateConvertOut:
    body = RateConvertIn.model_validate(
        {"amount": amount, "from_tax_type": from_tax_type, "assumptions": assumptions}
    )
    return rates.convert(body)


def case(out: RateConvertOut, bench: int) -> BenchCase:
    return next(c for c in out.cases if c.bench_weeks == bench)


def rate_of(bench_case: BenchCase, tax_type: str) -> Decimal:
    amount = next(e.amount for e in bench_case.equivalents if e.tax_type == tax_type)
    assert amount is not None
    return amount


def test_co_ofr_01_paid_hours_and_yearly_values_match_the_worked_examples() -> None:
    assert rates.paid_hours(4, DEFAULTS) == 1744
    assert round(rates.yearly_value(Decimal(130000), "salary", 4, DEFAULTS)) == 143332
    assert round(rates.yearly_value(Decimal(60), "c2c", 4, DEFAULTS)) == 93731
    assert round(rates.yearly_value(Decimal(75), "1099", 4, DEFAULTS)) == 117877
    assert round(rates.yearly_value(Decimal(75), "w2", 4, DEFAULTS)) == 130800


@pytest.mark.parametrize(
    ("bench", "c2c", "w2"),
    [(4, "90.82", "82.19"), (0, "83.19", None), (8, "99.99", None)],
)
def test_co_ofr_01_break_even_rates_for_a_130k_salary(bench: int, c2c: str, w2: str | None) -> None:
    found = case(convert("130000", "salary"), bench)
    assert abs(rate_of(found, "c2c") - Decimal(c2c)) <= Decimal("0.01")
    assert rate_of(found, "1099") == rate_of(found, "c2c")
    if w2:
        assert rate_of(found, "w2") == Decimal(w2)


def test_co_ofr_01_a_rate_comes_back_as_a_range_and_round_trips() -> None:
    out = convert("75", "c2c")
    assert [c.bench_weeks for c in out.cases] == [0, 4, 8]
    values = [c.yearly_value for c in out.cases]
    assert values[0] > values[1] > values[2]  # more unpaid weeks, less money
    salary = rate_of(case(out, 4), "salary")
    back = case(convert(str(salary), "salary"), 4)
    assert abs(rate_of(back, "c2c") - Decimal(75)) <= Decimal("0.02")
    assert all(e.tax_type != "c2c" for c in out.cases for e in c.equivalents)


def test_co_ofr_01_w2_benefits_and_edited_assumptions_count() -> None:
    plain = case(convert("130000", "salary"), 4)
    with_health = case(convert("130000", "salary", w2_health_value="8132"), 4)
    assert rate_of(with_health, "w2") == Decimal("77.52")  # (143,332 - 8,132) / 1,744
    assert rate_of(plain, "w2") == Decimal("82.19")
    longer = case(convert("75", "c2c", hours_per_week="45"), 4)
    assert longer.paid_hours > case(convert("75", "c2c"), 4).paid_hours


def test_co_ofr_01_self_employment_tax_stops_at_the_wage_base() -> None:
    below, above = Decimal(100000), Decimal(400000)
    assert float(rates.se_tax(below, DEFAULTS)) == pytest.approx(float(below) * 0.9235 * 0.153)
    capped = 0.124 * 184500 + 0.029 * float(above) * 0.9235
    assert float(rates.se_tax(above, DEFAULTS)) == pytest.approx(capped)


def test_co_ofr_02_every_assumption_comes_back_labelled(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.post(
            "/api/v1/rates/convert",
            json={"amount": "75", "from_tax_type": "c2c", "assumptions": {"net_days": 30}},
        )
        client.cookies.clear()
        signed_out = client.post(
            "/api/v1/rates/convert", json={"amount": "75", "from_tax_type": "c2c"}
        )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    named = {a["name"]: a for a in body["assumptions"]}
    assert named["net_days"]["value"] == "30"
    assert named["ss_wage_base"] == {
        "name": "ss_wage_base",
        "value": "184500",
        "editable": False,
        "label": "fact",
        "source_url": "https://www.ssa.gov/news/en/cola/factsheets/2026.html",
        "checked_on": "2026-12-09",
    }
    assert named["employer_health"]["label"] == "fact"
    assert "not tax advice" in body["note"].lower()
    assert signed_out.status_code == 401


@pytest.mark.parametrize(
    "days_off",
    [
        {"holidays": "30", "vacation": "30", "sick_used": "5"},  # 0 paid hours
        {"holidays": "30", "vacation": "60", "sick_used": "30"},  # fewer than 0
    ],
)
def test_co_ofr_01_too_few_paid_hours_is_refused_not_a_crash(
    world: World, days_off: dict[str, str]
) -> None:
    assumptions = {"hours_per_week": "10", **days_off}
    with signed_in_client("ravi@example.com") as client:
        answer = client.post(
            "/api/v1/rates/convert",
            json={"amount": "75", "from_tax_type": "c2c", "assumptions": assumptions},
        )
    assert answer.status_code == 422
    error = answer.json()["error"]
    assert error["code"] == "validation_failed"
    assert error["details"]["fields"][0]["loc"] == ["body", "assumptions", "hours_per_week"]


def test_co_ofr_01_a_value_below_nothing_has_no_matching_rate() -> None:
    out = convert("1", "c2c")  # $1/h does not cover the business costs
    found = case(out, 4)
    assert found.yearly_value < 0
    assert all(e.amount is None and e.note for e in found.equivalents)

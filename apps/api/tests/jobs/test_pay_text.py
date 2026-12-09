"""Pay read from the posting text when the board gives no pay field."""

import json
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.pay_text import pay_in_text

D = Decimal


@pytest.mark.parametrize(
    ("text", "low", "high", "currency", "period"),
    [
        ("Rate: $70/hr C2C", D(70), None, "USD", "hour"),
        ("Pay: $55-60/hr W2", D(55), D(60), "USD", "hour"),
        ("Rate: $40-45/hr depending on experience.", D(40), D(45), "USD", "hour"),
        ("$52-58/hr on W2.", D(52), D(58), "USD", "hour"),
        ("Budget: $80-90/hr.", D(80), D(90), "USD", "hour"),
        ("Rate $65/hr. 12 months.", D(65), None, "USD", "hour"),
        ("$70 - $85 per hour", D(70), D(85), "USD", "hour"),
        ("$70 to $85 an hour", D(70), D(85), "USD", "hour"),
        ("$45.50/hour", D("45.50"), None, "USD", "hour"),
        ("Hourly rate: $62", D(62), None, "USD", "hour"),
        ("USD 75 per hour", D(75), None, "USD", "hour"),
        ("75 USD/hr", D(75), None, "USD", "hour"),
        ("Rate: 70/hr C2C", D(70), None, "unknown", "hour"),
        ("$600/day", D(600), None, "USD", "day"),
        ("$600 per day", D(600), None, "USD", "day"),
        ("$2,000 a week", D(2000), None, "USD", "week"),
        ("$9,000/month", D(9000), None, "USD", "month"),
        (
            "Salary range: $105,000 - $125,000 per year, plus bonus.",
            D(105000),
            D(125000),
            "USD",
            "year",
        ),
        ("Compensation: $130,000\u2013$155,000 base + equity", D(130000), D(155000), "USD", "year"),
        ("Pay range: $115k-$140k.", D(115000), D(140000), "USD", "year"),
        ("Salary: $120K-$135K.", D(120000), D(135000), "USD", "year"),
        ("Full-time, $135k-$150k.", D(135000), D(150000), "USD", "year"),
        ("The base pay range is $118,000 to $142,000.", D(118000), D(142000), "USD", "year"),
        ("$95,000-$110,000.", D(95000), D(110000), "USD", "year"),
        ("Base pay $45,000 + commission (OTE $70,000).", D(45000), None, "USD", "year"),
        ("Salary: $170,000 - $200,000 + bonus.", D(170000), D(200000), "USD", "year"),
        ("Salary $115,000 - $135,000 a year plus benefits.", D(115000), D(135000), "USD", "year"),
        ("$120,000 annually", D(120000), None, "USD", "year"),
        ("$120,000/yr", D(120000), None, "USD", "year"),
        ("$120,000 per annum", D(120000), None, "USD", "year"),
        ("€60,000 - €70,000 per year", D(60000), D(70000), "EUR", "year"),
        ("£450 per day outside IR35", D(450), None, "GBP", "day"),
        ("$140", D(140), None, "USD", "unknown"),  # hourly or daily: the book says unknown
        ("Rate: $150", D(150), None, "USD", "unknown"),
        ("Pay: $85", D(85), None, "USD", "unknown"),
        ("$65-75/hr on contract or $125k-$140k full-time.", D(65), D(75), "USD", "hour"),
        ("Junior Python Developer - Remote - $65/hr", D(65), None, "USD", "hour"),
        ("Full-time. $95/hr. A training fee of $150 is required.", D(95), None, "USD", "hour"),
        ("Client bill rate $95/hr; pay rate $75/hr.", D(75), None, "USD", "hour"),
    ],
)
def test_co_ing_11_pay_is_read_from_the_text(
    text: str, low: Decimal, high: Decimal | None, currency: str, period: str
) -> None:
    pay = pay_in_text(text)
    assert pay is not None
    assert (pay.min, pay.max, pay.currency, pay.period) == (low, high, currency, period)
    assert pay.raw_text in text


@pytest.mark.parametrize(
    "text",
    [
        "401(k) with 4% match.",
        "We offer a 401k and 20 days PTO.",
        "5+ years of Python.",
        "A $5,000 signing bonus.",
        "$500 home-office stipend and a $50 monthly internet reimbursement.",
        "Refer a friend and get $1,000.",
        "A training fee of $150 is required before onboarding.",
        "We raised $40M in 2025.",
        "Serving 9,000 clinics and 2,000,000 patients.",
        "Rate: competitive.",
        "We offer a $500 relocation package.",
        "Up to $5,000 per year for certifications.",
        "Laptop and a $100/month internet allowance.",
        "$2,500 annual learning budget.",
        "401(k) match up to $6,000 per year.",
        "Health insurance worth $12,000 per year.",
        "Per diem $150/day for travel.",
        "Manage $50,000 in monthly ad spend.",
        "Earn up to $1,000 per month in commissions.",
        "Bill rate: $90/hr (vendor).",
        "",
    ],
)
def test_co_ing_11_numbers_that_are_not_pay_are_ignored(text: str) -> None:
    assert pay_in_text(text) is None


def test_co_ing_11_gold_set_pay_matches_the_labels() -> None:
    path = Path(__file__).parent.parent / "fixtures" / "job_texts.json"
    postings: list[dict[str, Any]] = json.loads(path.read_text())["postings"]
    found = right = 0
    for posting in postings:
        pay = pay_in_text("\n".join(posting["description"]))
        label = posting["labels"]["pay"].replace(",", "")
        if pay is None or not label:
            continue
        found += 1
        right += pay.min in (Decimal(label), Decimal(label) * 1000)
    assert found >= 140  # 141 postings state pay
    assert right / found >= 0.95


def test_co_ing_11_gold_set_finds_no_pay_where_there_is_none() -> None:
    path = Path(__file__).parent.parent / "fixtures" / "job_texts.json"
    postings: list[dict[str, Any]] = json.loads(path.read_text())["postings"]
    without = [p for p in postings if not p["labels"]["pay"]]
    invented = [p["id"] for p in without if pay_in_text("\n".join(p["description"])) is not None]
    assert without
    assert len(invented) <= 0.02 * len(postings)


@pytest.mark.parametrize(
    "text", ["$" * 200_000, "$70 - " * 40_000, "70/hr " * 33_000, "1" * 200_000, "$1,000," * 28_000]
)
def test_co_ing_11_hostile_text_is_read_quickly(text: str) -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    pay_in_text(text)
    assert time.process_time() - started < 0.5

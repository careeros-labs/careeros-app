"""CO-ING-13: one opening posted by several vendors, found by a similarity score. Fictional data.

A score only ever suggests "maybe the same opening" for a person to judge; it never joins two
postings (only proof does, see test_requisitions.py).
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from careeros_api.jobs import requisitions as rq
from careeros_api.jobs.schemas import Pay

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
VENDOR_A = "Fictional Staffing A: End client: Example Bank. Java and Spring role."
VENDOR_B = "Fictional Staffing B. End-client - Example Bank, N.A.; long-term contract."


def hourly(low: int, high: int) -> Pay:
    return Pay(Decimal(low), Decimal(high), "USD", "hour", f"${low}-{high}/hr")


BASE = rq.opening(
    company="Fictional Staffing A",
    text=VENDOR_A,
    title="Senior Java Developer",
    place="Austin, TX",
    pay=hourly(60, 70),
    skills={"Java", "Spring", "Kafka"},
    first_seen=T0,
)


def test_co_ing_13_same_opening_from_two_vendors_scores_high() -> None:
    other = rq.opening(
        company="Fictional Staffing B",
        text=VENDOR_B,
        title="Sr. Java Developer",
        place="Austin TX",
        pay=hourly(65, 75),
        skills={"java", "spring", "kafka"},
        first_seen=T0 + timedelta(days=3),
    )
    assert BASE.employer == other.employer == "example bank"
    score = rq.similarity(BASE, other)
    assert score is not None
    assert score >= rq.SUGGEST_AT
    assert rq.similarity(other, BASE) == score


def test_co_ing_13_near_misses_stay_below_the_bar() -> None:
    near = {
        "another city": replace(BASE, place="dallas tx"),
        "another role": replace(BASE, title="java support analyst", skills=frozenset({"java"})),
        "rates far apart": replace(
            BASE, pay=(Decimal(120), Decimal(140)), skills=frozenset({"java", "spring"})
        ),
        "other skills": replace(BASE, skills=frozenset({"python", "django", "aws"})),
    }
    for why, other in near.items():
        score = rq.similarity(BASE, other)
        assert score is not None, why
        assert score < rq.SUGGEST_AT, why


def test_co_ing_13_never_compared_outside_the_block() -> None:
    assert rq.similarity(BASE, replace(BASE, employer="another bank")) is None
    assert rq.similarity(BASE, replace(BASE, employer="")) is None
    late = replace(BASE, first_seen=T0 + timedelta(days=rq.BLOCK_DAYS + 1))
    assert rq.similarity(BASE, late) is None


def test_co_ing_13_different_stated_requisition_ids_are_two_openings() -> None:
    a = replace(BASE, ids=frozenset({"R-1"}))
    assert rq.similarity(a, replace(BASE, ids=frozenset({"R-2"}))) is None
    assert rq.similarity(a, replace(BASE, ids=frozenset({"R-1"}))) == 1.0
    assert rq.similarity(a, BASE) == 1.0  # one side states no id: no proof either way


def test_co_ing_13_only_what_both_sides_state_counts() -> None:
    bare = replace(BASE, place="", pay=None)
    assert (
        rq.similarity(BASE, bare) == 1.0
    )  # a vendor that leaves out place and pay is not marked down
    title_only = replace(bare, skills=frozenset())
    assert rq.similarity(BASE, title_only) is None  # a title alone is too little to suggest
    title_and_city = replace(title_only, place=BASE.place)
    assert rq.similarity(BASE, title_and_city) is None  # two openings at one client in one city


def test_co_ing_13_pay_must_be_a_real_hourly_band() -> None:
    def band(low: int | None, high: int | None, period: str = "hour") -> object:
        low_d = None if low is None else Decimal(low)
        high_d = None if high is None else Decimal(high)
        return rq.opening("X", "", "Dev", "", Pay(low_d, high_d, "USD", period, ""), set(), T0).pay

    assert band(None, 90000, "year") is None
    assert band(0, 70) is None  # zero is not a rate
    assert band(-5, -1) is None
    assert band(80, 60) is None  # low above high
    assert band(None, 70) == (Decimal(70), Decimal(70))


def test_co_ing_13_a_time_without_a_zone_is_read_as_utc() -> None:
    bare_time = rq.opening(
        "Fictional Staffing A",
        VENDOR_A,
        "Senior Java Developer",
        "Austin TX",
        None,
        {"java", "spring", "kafka"},
        T0.replace(tzinfo=None),
    )
    assert bare_time.first_seen == T0
    assert rq.similarity(BASE, bare_time) == 1.0

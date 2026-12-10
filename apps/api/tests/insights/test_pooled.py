"""CO-PRIV-05 / CO-MET-05: every number built from many people's data goes through
insights/pooled.py, which applies the book's rules P2-P8 (careeros-architecture
research/notes/parts/metrics.md Q2; product/requirements.md CO-PRIV-05, CO-MET-05)."""

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest

from careeros_api.insights import pooled
from careeros_api.insights.pooled import NeverPoolError, Row

SECRET = b"test-secret"
WEEK = "2026-W50"
T0 = datetime(2026, 12, 1, tzinfo=UTC)


def rows(people: int, each: int = 1, value: float = 1.0) -> list[Row]:
    return [
        Row(person=f"p{p}", at=T0 + timedelta(days=i), value=value)
        for p in range(people)
        for i in range(each)
    ]


def count(cell: str, rs: list[Row]) -> int | None:
    return pooled.pooled_count(cell, rs, secret=SECRET, release=WEEK)


def test_co_priv_05_fewer_than_10_people_give_nothing() -> None:
    assert count("metric=replied", rows(9)) is None
    assert count("metric=replied", rows(10)) is not None
    assert pooled.pooled_median("metric=days", rows(9), secret=SECRET, release=WEEK) is None
    assert (
        pooled.pooled_rate("metric=replied", rows(9), parent=0.5, secret=SECRET, release=WEEK)
        is None
    )


def test_co_met_05_one_person_with_50_rows_is_still_one_person() -> None:
    assert count("metric=replied", rows(1, each=50) + rows(8)) is None  # p0 twice: 9 people


def test_co_met_05_each_person_adds_at_most_5_rows_the_newest() -> None:
    heavy = [Row("heavy", T0 + timedelta(days=i), float(100 + i)) for i in range(30)]
    capped = pooled.capped(heavy + rows(9))
    mine = sorted(r.value for r in capped if r.person == "heavy")
    assert mine == [125.0, 126.0, 127.0, 128.0, 129.0]
    # One heavy person cannot move the median: 9 people at 1 day, 5 capped rows at 100+ days.
    out = pooled.pooled_median("metric=days", heavy + rows(9), secret=SECRET, release=WEEK)
    assert out is not None
    assert out.value == 1.0


def test_co_met_05_small_groups_borrow_from_the_parent() -> None:
    # Book P4 example: 12 of 40 raw, parent 8%, m = 20 -> (12 + 1.6) / (40 + 20) = 22.7%. The
    # book shrinks below 20, so 40 is not shrunk; 12 of 15 people is.
    yes = [Row(f"y{i}", T0, 1.0) for i in range(3)]
    no = [Row(f"n{i}", T0, 0.0) for i in range(12)]
    out = pooled.pooled_rate("metric=replied", yes + no, parent=0.08, secret=SECRET, release=WEEK)
    assert out is not None
    assert out.estimated
    assert out.value == pytest.approx((3 + 20 * 0.08) / (15 + 20))
    assert out.low is not None
    assert out.high is not None
    assert out.low <= out.value <= out.high
    many = [Row(f"y{i}", T0, 1.0) for i in range(12)] + [Row(f"n{i}", T0, 0.0) for i in range(28)]
    raw = pooled.pooled_rate("metric=replied", many, parent=0.08, secret=SECRET, release=WEEK)
    assert raw is not None
    assert not raw.estimated
    assert raw.value == pytest.approx(0.3)


def test_co_met_05_a_median_comes_with_the_7th_to_17th_value_for_23() -> None:
    # Book P5: for n = 23 the 95% range is the 7th to the 17th sorted value.
    rs = [Row(f"p{i}", T0, float(i + 1)) for i in range(23)]
    out = pooled.pooled_median("metric=days", rs, secret=SECRET, release=WEEK)
    assert out is not None
    assert (out.value, out.low, out.high) == (12.0, 7.0, 17.0)


def test_co_met_05_shown_people_are_noised_rounded_to_5_and_stable_in_a_week() -> None:
    shown = count("metric=replied", rows(23))
    assert shown is not None
    assert shown % 5 == 0
    assert shown >= pooled.MIN_PEOPLE
    # Asking again in the same week gives the same number, so asking many times cannot
    # average the noise away.
    assert all(count("metric=replied", rows(23)) == shown for _ in range(5))


def test_co_met_05_the_noise_is_laplace_with_epsilon_1_and_bounded() -> None:
    noises = [pooled.noise(SECRET, f"metric=m{i}", WEEK, 23) for i in range(4000)]
    assert max(abs(n) for n in noises) <= pooled.NOISE_BOUND
    # Laplace with scale 1/epsilon = 1 has a mean distance of 1 from zero.
    assert 0.9 < sum(abs(n) for n in noises) / len(noises) < 1.1
    assert pooled.noise(SECRET, "metric=m1", "2026-W51", 23) != noises[1]  # new week, new draw


def test_co_met_05_the_release_is_the_iso_week() -> None:
    assert pooled.release_of(datetime(2026, 12, 10, 8, tzinfo=UTC)) == "2026-W50"
    assert pooled.release_of(datetime(2026, 12, 14, tzinfo=UTC)) == "2026-W51"


@pytest.mark.parametrize(
    "cell",
    [
        "metric=mail_body",
        "metric=vendor_rate;vendor=acme",
        "company=acme;visa=h1b;metric=replied",
        "gender=f;company=acme;metric=replied",
        "company=acme;age=40;metric=replied",
        # CO-PRIV-06: work status is never pooled, with or without a company.
        "metric=replied;visa=h1b",
        "metric=replied;work_status=opt",
        "metric=replied;citizenship=gc",
        "metric=replied;sponsorship=needed",
        "metric=replied;opt_end=2027-01",
        # Fail closed: any grouping not on the allow-list, and a cell without a metric.
        "metric=replied;gender=f",
        "metric=replied;ethnicity=x",
        "metric=replied;veteran=yes",
        "metric=replied;Visa=h1b",
        "company=acme",
        "metric=replied;metric=mail_body",
        "metric=mail_body;metric=replied",
    ],
)
def test_co_met_05_never_pool_cells_are_refused(cell: str) -> None:
    with pytest.raises(NeverPoolError):
        count(cell, rows(50))


def test_co_priv_05_no_person_key_comes_out() -> None:
    out = pooled.pooled_median("metric=days", rows(12), secret=SECRET, release=WEEK)
    assert out is not None
    assert {f.name for f in dataclasses.fields(out)} == {
        "value",
        "low",
        "high",
        "people",
        "estimated",
    }
    assert "p0" not in repr(out)


def test_co_met_05_the_book_cells_are_allowed() -> None:
    for cell in ("ats=greenhouse;company=acme;metric=days_to_reply", "metric=replied"):
        assert count(cell, rows(12)) is not None

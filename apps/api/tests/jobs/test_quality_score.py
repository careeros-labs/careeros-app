"""Job quality score (CO-ING-06, 3rd pass): rules only, computed on read; every part has its points
and one plain dated reason (the CO-ING-08 facts). The number is never shown, only the reasons."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.quality_score import quality_score
from careeros_api.jobs.schemas import (
    CompanyOut,
    JobCard,
    Money,
    PayOut,
    QualityFlagOut,
    RequisitionOut,
)
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

NOW = datetime(2027, 3, 1, 12, tzinfo=UTC)
WORDS = " ".join(["word"] * 120)


def flag(code: str, level: str) -> QualityFlagOut:
    return QualityFlagOut(code=code, level=level, reason="A sign.", quote="the words")  # type: ignore[arg-type]


def card(**over: Any) -> JobCard:
    fields: dict[str, Any] = {
        "posted_at": NOW - timedelta(days=5),
        "first_seen_at": NOW - timedelta(days=5),
        "requisition": RequisitionOut.model_construct(
            first_seen_at=NOW - timedelta(days=5), repost_count=0, copies=1
        ),
        "quality_flags": [],
        "pay": PayOut(min=Money(amount="70", currency="USD", period="hour"), max=None, quote="$70"),
        "locations": ["Austin, TX"],
        "workplace": None,
        "company": CompanyOut.model_construct(kind="employer"),
    }
    return JobCard.model_construct(**(fields | over))


def parts(result: Any) -> list[tuple[str, int, str]]:
    return [(p.code, p.points, p.reason) for p in result.parts]


def test_co_ing_06_a_clean_job_scores_100_and_still_shows_its_good_facts() -> None:
    result = quality_score(card(), WORDS, NOW)
    assert result.score == 100
    assert parts(result) == [
        ("days_open", 0, "Open 5 days"),
        ("reposts", 0, "Not reposted"),
        ("pay", 0, "Pay given"),
        ("place", 0, "Place given"),
        ("poster", 0, "Posted by the employer"),
        ("description", 0, "Full description"),
    ]


def test_co_ing_06_every_bad_fact_costs_points_and_the_score_stays_at_least_0() -> None:
    old = card(
        posted_at=NOW - timedelta(days=2),  # a repost resets the date; the opening is older
        requisition=RequisitionOut.model_construct(
            first_seen_at=NOW - timedelta(days=75), repost_count=3, copies=4
        ),
        quality_flags=[
            flag("asks_fee", "high"),
            flag("chat_app", "high"),
            flag("early_id_request", "check"),
            flag("ghost_evergreen", "check"),
        ],
        pay=None,
        locations=[],
        company=CompanyOut.model_construct(kind="staffing_agency"),
    )
    result = quality_score(old, "Great job. Apply now.", NOW)
    assert result.score == 0
    assert parts(result) == [
        ("days_open", -20, "Open 75 days"),
        ("reposts", -15, "Reposted 3 times"),
        ("always_open", -15, "Says it is always hiring"),
        ("scam_signs", -40, "2 scam signs"),
        ("check_signs", -5, "1 thing to check"),
        ("pay", -10, "No pay given"),
        ("place", -5, "No place given"),
        ("poster", -5, "Posted by a staffing agency"),
        ("copies", -5, "4 copies of this opening are open"),
        ("description", -10, "Short description (4 words)"),
    ]


def test_co_ing_06_a_month_old_job_reposted_once_loses_a_little() -> None:
    month = card(
        posted_at=None,
        first_seen_at=NOW - timedelta(days=45),
        requisition=RequisitionOut.model_construct(
            first_seen_at=NOW - timedelta(days=45), repost_count=1, copies=2
        ),
    )
    result = quality_score(month, WORDS, NOW)
    assert result.score == 85
    assert parts(result)[:2] == [
        ("days_open", -10, "Open 45 days"),
        ("reposts", -5, "Reposted once"),
    ]


def test_co_ing_06_a_private_job_with_an_unknown_poster_has_no_repost_or_poster_part() -> None:
    private = card(
        posted_at=NOW, first_seen_at=NOW, requisition=None, company=None, workplace="remote"
    )
    result = quality_score(private, WORDS, NOW)
    assert [p.code for p in result.parts] == ["days_open", "pay", "place", "description"]
    assert result.parts[0].reason == "Open today"
    assert result.score == 100


@pytest.mark.anyio
async def test_co_ing_06_search_and_detail_carry_the_score_and_its_reasons(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        java = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][2]
        detail = client.get(f"/api/v1/jobs/{java['id']}").json()
    assert detail["quality"] == java["quality"]
    reasons = {p["code"]: (p["points"], p["reason"]) for p in java["quality"]["parts"]}
    # "Spring Boot. C2C or W2.": posted 10 days ago by the employer, with pay and a place.
    assert reasons["days_open"] == (0, f"Open {detail['activity']['days_open']} days")
    assert reasons["pay"] == (0, "Pay given")
    assert reasons["poster"] == (0, "Posted by the employer")
    assert reasons["description"] == (-10, "Short description (5 words)")
    assert java["quality"]["score"] == 100 + sum(p for p, _ in reasons.values())

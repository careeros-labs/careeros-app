"""Minimum pay: a job is hidden only when its STATED USD pay is below the floor. No pay is never
low pay. Fictional jobs."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from tests.autopilot.test_runs import post_jobs
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
SEARCH = "/api/v1/jobs/search"


def search(client: TestClient, marker: str, **params: float | str) -> tuple[list[str], int]:
    body = client.get(SEARCH, params={"q": marker, "limit": 50, **params}).json()
    return sorted(i["title"].split()[-1] for i in body["items"]), body["hidden_below_floor"]


async def jobs(ingest_pool: AsyncConnectionPool) -> str:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {
            "low": "Pay: $60/hr.",
            "equal": "Pay: $70/hr.",
            "high": "Pay: $90/hr.",
            "range": "Pay: $50-$80/hr.",
            "yearlow": "Salary: $120,000 per year.",
            "yearhigh": "Salary: $160,000 per year.",
            "none": "C2C only.",
        },
    )
    return marker


async def test_min_pay_hides_only_stated_pay_below_the_floor(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        every, none_hidden = search(client, marker)
        hourly, hidden = search(client, marker, min_rate=70)
        yearly, year_hidden = search(client, marker, min_rate=145600, min_rate_unit="year")
    assert len(every) == 7
    assert none_hidden == 0
    # Equal passes, a range passes by its top figure, no pay stays; $120k/yr is $57.7/hr.
    assert hourly == ["equal", "high", "none", "range", "yearhigh"]
    assert hidden == 2
    # $70/hr is $145,600 a year: the same answer in the other unit.
    assert yearly == hourly
    assert year_hidden == 2


async def test_min_pay_is_what_the_request_says_not_anyones_profile(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await jobs(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        every, hidden = search(client, marker)
    assert len(every) == 7
    assert hidden == 0


async def test_min_pay_keeps_what_it_cannot_compare(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(
        ingest_pool,
        marker,
        "Example Bank",
        {
            "pounds": "Pay: £20/hr.",
            "daily": "Pay: $100/day.",
            "weekly": "Pay: $200/week.",
            "monthly": "Pay: $300/month.",
            "words": "Pay: $abc/hr, negotiable.",
            "backwards": "Pay: $90-$60/hr.",  # the top figure counts, whichever order it is in
        },
    )
    with signed_in_client(fresh_email()) as client:
        kept, hidden = search(client, marker, min_rate=70)
    assert kept == ["backwards", "daily", "monthly", "pounds", "weekly", "words"]
    assert hidden == 0


async def test_min_pay_counts_hidden_jobs_among_the_newest_matches_only(
    ingest_pool: AsyncConnectionPool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {str(n): "Pay: $10/hr." for n in range(5)})
    monkeypatch.setattr(repo, "COUNT_CAP", 3)
    with signed_in_client(fresh_email()) as client:
        kept, hidden = search(client, marker, min_rate=70)
    assert kept == []
    assert hidden == 3

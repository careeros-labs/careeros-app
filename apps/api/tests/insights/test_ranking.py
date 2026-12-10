"""Ranking quality from your own use (CO-EVAL-03): of the jobs shown to you in a top 25 in the
last 30 days, the share you saved or applied to, each weighted by 1 / the chance its place was
seen (clipped at 10). A job never shown has no label. Below 100 shown jobs: not enough data."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.insights.ranking import measure
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

URL = "/api/v1/insights/ranking"


def test_co_eval_03_a_save_at_the_top_counts_once() -> None:
    out = measure([(1, True)] * 10 + [(2, False)] * 90)
    assert (out.shown, out.saved_or_applied, out.enough_data) == (100, 10, True)
    assert out.precision_at_25 == pytest.approx(0.10)
    assert out.text == "About 10% of the top 25 jobs we showed you were worth saving or applying."


def test_co_eval_03_a_save_lower_down_weighs_more_up_to_10() -> None:
    low = measure([(5, True)] + [(1, False)] * 99)
    clipped = measure([(25, True)] + [(1, False)] * 99)
    assert low.precision_at_25 == pytest.approx(0.05)  # seen 1 time in 5: weight 5
    assert clipped.precision_at_25 == pytest.approx(0.10)  # weight 25, clipped at 10


def test_co_eval_03_the_share_never_goes_above_1() -> None:
    assert measure([(25, True)] * 100).precision_at_25 == 1.0


def test_co_eval_03_too_few_shown_jobs_say_not_enough_data_yet() -> None:
    out = measure([(1, True)] * 99)
    assert (out.enough_data, out.precision_at_25, out.needed) == (False, None, 100)
    assert out.text == "Not enough data yet: 99 of 100 shown jobs."


async def test_co_eval_03_counts_your_own_shown_and_saved_jobs(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(f"rank-{uuid7().hex[-10:]}@example.com") as client:
        assert client.get(URL).json()["shown"] == 0  # another person's log never counts
        first = client.get("/api/v1/jobs/search", params={"q": marker, "limit": 2}).json()
        params = {"q": marker, "limit": 2, "cursor": first["next_cursor"]}
        client.get("/api/v1/jobs/search", params=params)
        saved = client.post("/api/v1/applications", json={"job_id": first["items"][1]["id"]})
        assert saved.status_code == 201, saved.text
        body = client.get(URL).json()
        client.cookies.clear()
        assert client.get(URL).status_code == 401
    assert (body["days"], body["shown"], body["saved_or_applied"]) == (30, 3, 1)
    assert (body["enough_data"], body["precision_at_25"]) == (False, None)

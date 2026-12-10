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


FOUR_LISTS = [position for _ in range(4) for position in range(1, 26)]  # 100 shown jobs


def test_co_eval_03_saves_low_in_the_list_weigh_more_in_both_parts_of_the_share() -> None:
    # 10 saved at places 16-25 weigh 10 each; all 100 shown weigh 4 x (1+...+10 + 15 x 10) = 820.
    rows = [(p, i < 25 and p >= 16) for i, p in enumerate(FOUR_LISTS)]
    out = measure(rows)
    assert (out.shown, out.saved_or_applied, out.enough_data) == (100, 10, True)
    assert out.precision_at_25 == pytest.approx(100 / 820)
    assert out.text == (
        "Estimate: about 12% of the top 25 jobs we showed you were worth saving or applying."
    )


def test_co_eval_03_twenty_saved_at_place_10_of_100_there_is_20_percent() -> None:
    out = measure([(10, True)] * 20 + [(10, False)] * 80)
    assert out.precision_at_25 == pytest.approx(0.20)


def test_co_eval_03_a_save_at_the_top_weighs_1_and_places_past_10_weigh_10() -> None:
    top = measure([(1, True)] + [(1, False)] * 99)
    clipped = measure([(25, True)] + [(10, False)] * 99)
    assert top.precision_at_25 == pytest.approx(0.01)
    assert clipped.precision_at_25 == pytest.approx(0.01)  # weight 25 clipped to 10, like the rest


def test_co_eval_03_everything_saved_is_100_percent() -> None:
    assert measure([(p, True) for p in FOUR_LISTS]).precision_at_25 == pytest.approx(1.0)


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

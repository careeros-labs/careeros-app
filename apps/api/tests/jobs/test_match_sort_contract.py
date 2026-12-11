"""The match sort is in the contract before it is built, so the web can be built on mocks."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.jobs.test_store import new_board, posting, save
from tests.support.client import signed_in_client

SEARCH = "/api/v1/jobs/search"


def test_b18_match_sort_answers_not_built_until_it_is_built(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        answer = client.get(SEARCH, params={"sort": "match"})
    assert answer.status_code == 501
    assert answer.json()["error"]["code"] == "not_built"


def test_b18_match_sort_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        assert client.get(SEARCH, params={"sort": "match"}).status_code == 401


@pytest.mark.anyio
async def test_b18_cards_have_a_resume_closeness_that_stays_empty_until_the_match_sort(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    board = await new_board(ingest_pool)
    marker = f"zc{uuid7().hex[-10:]}"
    job = replace(posting(marker), title=f"Data Engineer {marker}")
    await save(ingest_pool, board, [job], datetime.now(UTC))
    with signed_in_client("ravi@example.com") as client:
        items = client.get(SEARCH, params={"q": marker}).json()["items"]
    assert len(items) == 1
    assert items[0]["resume_closeness"] is None

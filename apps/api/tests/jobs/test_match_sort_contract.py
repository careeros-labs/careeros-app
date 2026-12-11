"""Job cards carry resume_closeness, empty outside the match sort (it compares nothing else)."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.jobs.test_store import new_board, posting, save
from tests.support.client import signed_in_client

SEARCH = "/api/v1/jobs/search"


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

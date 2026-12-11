"""A paused board is never read again, so its jobs are never checked (#363 follow-up). They are
never closed without proof (someone may have saved one); instead a card says when the job was last
seen open, "New today" leaves them out, and the default list leaves them out after 30 days unseen.
Fictional jobs only."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.platform.db import scoped_tx
from careeros_api.sources import service
from tests.conftest import World
from tests.sources.test_untrusted_boards import new_board, resolver, task_for, web
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
SEARCH = "/api/v1/jobs/search"


async def board_with_job(ingest_pool: AsyncConnectionPool, marker: str, name: str) -> object:
    board_id = await new_board(ingest_pool)
    one = [
        {
            "id": f"{marker}-{name}",
            "text": f"Analyst {marker} {name}",
            "hostedUrl": f"https://jobs.lever.co/a/{marker}{name}",
        }
    ]
    await service.make_read_board(ingest_pool, web(json.dumps(one).encode()), resolver)(
        task_for(board_id)
    )
    return board_id


def cards(marker: str) -> dict[str, Any]:
    with signed_in_client(f"paused-{uuid7().hex[-10:]}@example.com") as client:
        items = client.get(SEARCH, params={"q": marker}).json()["items"]
    return {item["title"].split()[-1]: item for item in items}


async def test_a_job_on_a_paused_board_says_when_it_was_last_seen_open(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    board_id = await board_with_job(ingest_pool, marker, "kept")
    before = cards(marker)["kept"]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE boards SET status = 'paused' WHERE id = %s", (board_id,))
    after = cards(marker)["kept"]
    assert before["unchecked_since"] is None
    assert after["unchecked_since"] == after["last_checked_at"] is not None
    assert after["closed"] is False  # never closed without proof


async def test_after_30_days_unseen_a_paused_boards_job_leaves_the_default_list(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    paused = await board_with_job(ingest_pool, marker, "paused")
    await board_with_job(ingest_pool, marker, "live")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE boards SET status = 'paused' WHERE id = %s", (paused,))
        conn.execute(
            "UPDATE jobs SET last_seen_at = now() - interval '31 days'"
            " WHERE source_job_id IN (%s, %s)",
            (f"{marker}-paused", f"{marker}-live"),
        )
    assert sorted(cards(marker)) == ["live"]  # an active board's job is read again, so it stays


async def test_new_today_leaves_out_jobs_whose_board_is_paused(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    paused = await board_with_job(ingest_pool, marker, "paused")
    await board_with_job(ingest_pool, marker, "live")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE boards SET status = 'paused' WHERE id = %s", (paused,))
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        rows = await repo.fresh_jobs(
            conn, ravi.workspace_id, datetime.now(UTC) - timedelta(hours=1), [marker], 500
        )
    assert sorted(r["title"].split()[-1] for r in rows if marker in r["title"]) == ["live"]

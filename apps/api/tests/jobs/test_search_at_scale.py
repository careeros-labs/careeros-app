"""NFR-01 / NFR-03: the jobs list stays fast at a million jobs (tools/search_benchmark.py times it).

The test database holds a few hundred jobs, too few for real timings, so these tests check what the
speed rests on: the list reads jobs_newest_idx (no sort of every open job) and counts stop at
COUNT_CAP. With other scans and sorting priced out, the planner shows whether the index can serve
the query at all; on a big table it is what the planner picks."""

import json
from typing import Any

import pytest
from psycopg import AsyncConnection, sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.repo import JobFilters
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def nodes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [plan, *(n for child in plan.get("Plans", []) for n in nodes(child))]


async def plan_of(conn: AsyncConnection, filters: JobFilters) -> list[dict[str, Any]]:
    where, params = repo._where(filters)
    # Other plans are only priced out, never forbidden: a missing index still gives a plan, with
    # a sort or another scan in it.
    for plan in ("seqscan", "bitmapscan", "sort"):
        await conn.execute(sql.SQL("SET LOCAL {} = off").format(sql.Identifier(f"enable_{plan}")))
    cur = await conn.execute(
        sql.SQL("EXPLAIN (FORMAT JSON) ") + repo._newest(where, sql.Literal(26)), params
    )
    row = await cur.fetchone()
    assert row is not None
    return nodes(row[0][0]["Plan"])


@pytest.mark.parametrize(
    "filters",
    [
        JobFilters(),
        JobFilters(sponsors_visa=True, hide_staffing=True, hide_ghost=True, hide_applied=True),
        JobFilters(exclude_companies=("Example Bank",), exclude_words=("recruiter",)),
    ],
    ids=["default list", "chips", "hide list"],
)
async def test_nfr_03_the_jobs_list_walks_the_newest_index_without_sorting(
    app_pool: AsyncConnectionPool, world: World, filters: JobFilters
) -> None:
    async with scoped_tx(
        app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
    ) as conn:
        plan = await plan_of(conn, filters)
    jobs = [n for n in plan if n.get("Relation Name") == "jobs" and n.get("Alias") == "j"]
    assert [n.get("Index Name") for n in jobs] == ["jobs_newest_idx"], json.dumps(plan)
    assert not [n for n in plan if n["Node Type"] in ("Sort", "Incremental Sort")], json.dumps(plan)


async def test_nfr_03_counts_stop_at_the_cap(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = await seed(ingest_pool)  # three jobs
    monkeypatch.setattr(repo, "COUNT_CAP", 2)
    async with scoped_tx(
        app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
    ) as conn:
        newest, total = await repo.search_jobs(conn, JobFilters(q=marker), None, 10)
        best, _ = await repo.search_jobs(conn, JobFilters(q=marker), None, 10, "quality")
    assert (len(newest), total) == (3, 2)
    # Quality ranks the newest COUNT_CAP matches only.
    assert {row["id"] for row in best} == {row["id"] for row in newest[:2]}

"""Re-enriching stored jobs when the fact rules change: no board is read again."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

import anyio
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import re_enrich, repo
from careeros_api.jobs.facts import RULES_VERSION
from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker.runner import run_once
from tests.conftest import World
from tests.jobs.test_store import new_board, save

pytestmark = pytest.mark.anyio

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
OLD = T0 - timedelta(days=30)


def senior(job_id: str, text: str = "This is a 6-month contract role.") -> RawJob:
    return RawJob(
        source_job_id=job_id,
        title="Senior Data Engineer",
        url=f"https://jobs.example.com/{job_id}",
        text=text,
        locations=("Austin, TX",),
        workplace="Hybrid",
        workplace_quote="Hybrid",
        employment="Contractor",
        pay=Pay(Decimal("60"), Decimal("70.50"), "USD", "hour", "60-70.50 USD hourly"),
    )


def facts_of(admin_db: str, source: str) -> dict[str, tuple[str, dict[str, Any], datetime]]:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT j.source_job_id, f.rules_version, f.facts, f.enriched_at"
            " FROM jobs j JOIN job_facts f ON f.job_id = j.id WHERE j.source = %s",
            (source,),
        ).fetchall()
    return {key: (version, facts, at) for key, version, facts, at in rows}


def make_old(admin_db: str, source: str) -> None:
    """What the source-1 rules wrote: no level, and the type only from the board's field."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE job_facts f SET rules_version = 'source-1', enriched_at = %s,"
            " facts = (f.facts - 'level') || CASE WHEN f.facts->'employment_type'->>'source'"
            "  = 'source_field' THEN '{}' ELSE '{\"employment_type\": {\"value\": \"unknown\"}}'"
            "  END::jsonb"
            " FROM jobs j WHERE j.id = f.job_id AND j.source = %s",
            (OLD, source),
        )


def stale_public(admin_db: str) -> int:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT count(*) FROM jobs j LEFT JOIN job_facts f ON f.job_id = j.id"
            " WHERE j.owner_workspace_id IS NULL"
            " AND (f.job_id IS NULL OR f.rules_version <> %s)",
            (RULES_VERSION,),
        ).fetchone()
    assert row is not None
    return int(row[0])


async def until_done(ingest_pool: AsyncConnectionPool) -> None:
    while await re_enrich.batch(ingest_pool, 200):
        pass


async def test_co_ing_05_old_facts_get_the_new_rules_without_reading_the_board(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    textless = RawJob("2", "Staff Engineer (Contract)", "https://jobs.example.com/2", "")
    await save(ingest_pool, board, [senior("1"), textless], T0)
    fresh = facts_of(admin_db, board[2])
    make_old(admin_db, board[2])
    await until_done(ingest_pool)
    after = facts_of(admin_db, board[2])
    for key in ("1", "2"):
        assert after[key][0] == RULES_VERSION
        assert after[key][1] == fresh[key][1]  # the same facts a fresh board read writes
        assert after[key][2] > OLD
    assert after["1"][1]["level"]["value"] == "senior"
    assert after["1"][1]["employment_type"] == {
        "value": "contract",
        "quote": "Contractor",
        "source": "source_field",
        "confidence": 1.0,
    }
    assert after["1"][1]["location"]["value"] == ["Austin, TX"]
    assert after["1"][1]["workplace"]["value"] == "hybrid"
    assert after["1"][1]["pay"]["value"]["max"] == "70.50"
    assert after["2"][1]["level"]["value"] == "staff"
    assert after["2"][1]["employment_type"]["value"] == ["contract"]


async def test_co_ing_05_a_job_on_the_current_rules_is_not_touched(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [senior("1")], T0)
    await until_done(ingest_pool)
    assert facts_of(admin_db, board[2])["1"][2] == T0


async def test_nfr_09_captured_private_job_keeps_its_owner_and_stays_hidden(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    old = {"level": {"value": "unknown"}}
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES ('capture', %s, 'https://x.example/job', 'Senior Analyst', '', '{}', '\\x00',"
            " now(), now(), %s, %s) RETURNING id",
            (uuid7().hex, world.ravi.workspace_id, world.ravi.user_id),
        ).fetchone()
        assert row is not None
        conn.execute(
            "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
            " VALUES (%s, 1, 'source-1', %s, %s)",
            (row[0], json.dumps(old), OLD),
        )
    job_id: UUID = row[0]
    await until_done(ingest_pool)
    with psycopg.connect(admin_db) as conn:
        kept = conn.execute(
            "SELECT j.owner_workspace_id, f.rules_version, f.facts FROM jobs j"
            " JOIN job_facts f ON f.job_id = j.id WHERE j.id = %s",
            (job_id,),
        ).fetchone()
    assert kept == (world.ravi.workspace_id, "source-1", old)

    async def sees(who: Any) -> int:
        async with scoped_tx(app_pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            cur = await conn.execute("SELECT count(*) FROM job_facts WHERE job_id = %s", (job_id,))
            found = await cur.fetchone()
        assert found is not None
        return int(found[0])

    assert (await sees(world.ravi), await sees(world.meera)) == (1, 0)


async def test_co_ing_05_batches_continue_until_nothing_is_left(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    huge = "Contract role. " + "x" * 200_000
    await save(ingest_pool, board, [senior(str(n)) for n in range(4)] + [senior("4", huge)], T0)
    make_old(admin_db, board[2])
    handlers = {re_enrich.TASK_KIND: re_enrich.make_handler(ingest_pool, queue_pool, size=2)}
    assert await re_enrich.enqueue(queue_pool)
    assert not await re_enrich.enqueue(queue_pool)  # already waiting: one start, not two
    runs = 0
    while await run_once(queue_pool, handlers, "test-worker", timedelta(seconds=60)):
        runs += 1
        assert runs < 500
    assert runs >= 3
    assert {v[0] for v in facts_of(admin_db, board[2]).values()} == {RULES_VERSION}
    with psycopg.connect(admin_db) as conn:
        left = conn.execute(
            "SELECT count(*) FROM tasks WHERE kind = %s", (re_enrich.TASK_KIND,)
        ).fetchone()
    assert left == (0,)


async def test_co_ing_05_two_runs_at_once_write_each_job_once(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [senior(str(n)) for n in range(6)], T0)
    make_old(admin_db, board[2])
    stale = stale_public(admin_db)
    written: list[int] = []

    async def one() -> None:
        written.append(await re_enrich.batch(ingest_pool, 1000))

    with anyio.fail_after(30):
        async with anyio.create_task_group() as group:
            group.start_soon(one)
            group.start_soon(one)
    assert sum(written) == stale
    assert stale_public(admin_db) == 0


async def test_co_ing_05_a_run_that_saw_old_facts_writes_nothing_again(
    ingest_pool: AsyncConnectionPool, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The two-runs race, made repeatable: run B's query snapshot was taken before run A
    committed, so B still sees A's jobs as stale. Here B's query is made to see every job as
    stale; the write itself must then change nothing and count nothing."""
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [senior(str(n)) for n in range(3)], T0)
    make_old(admin_db, board[2])
    await re_enrich.batch(ingest_pool, 100_000)  # run A: every public job is current now
    assert stale_public(admin_db) == 0
    before = facts_of(admin_db, board[2])
    old_view = repo._STALE.replace(
        "AND (f.job_id IS NULL OR f.rules_version <> %s OR f.schema_version <> %s)",
        "AND %s::text IS NOT NULL AND %s::text IS NOT NULL",
    )
    assert old_view != repo._STALE  # the query text this test relies on is still there
    monkeypatch.setattr(repo, "_STALE", old_view)
    written = await re_enrich.batch(ingest_pool, 100_000)  # run B with its old view
    assert written == 0
    assert facts_of(admin_db, board[2]) == before  # not rewritten: enriched_at is unchanged

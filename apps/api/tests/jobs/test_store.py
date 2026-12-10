"""Saving jobs: new, unchanged and changed jobs, expiry, and who may see which job."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from tests.conftest import World

pytestmark = pytest.mark.anyio

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def posting(job_id: str, text: str = "Build things.") -> RawJob:
    return RawJob(
        source_job_id=job_id,
        title="Data Engineer",
        url=f"https://jobs.example.com/{job_id}",
        text=text,
        locations=("Remote - US",),
    )


async def new_board(ingest_pool: AsyncConnectionPool) -> tuple[UUID, UUID, str]:
    source = f"test-{uuid7().hex}"
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company = await repo.ensure_company(conn, f"Example Bank {source}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host) VALUES (%s, 'greenhouse', %s, 'x')"
            " RETURNING id",
            (company, f"https://boards.greenhouse.io/{source}"),
        )
        row = await cur.fetchone()
    assert row is not None
    return row[0], company, source


async def save(
    pool: AsyncConnectionPool, board: tuple[UUID, UUID, str], jobs: list[RawJob], at: datetime
) -> repo.UpsertCounts:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        return await repo.upsert_postings(conn, board, jobs, at)


def job_row(admin_db: str, source: str, job_id: str) -> tuple[object, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT status, first_seen_at, last_seen_at, raw_text FROM jobs"
            " WHERE source = %s AND source_job_id = %s",
            (source, job_id),
        ).fetchone()


async def test_co_ing_01_same_content_only_moves_last_seen(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    first = await save(ingest_pool, board, [posting("1"), posting("2")], T0)
    again = await save(ingest_pool, board, [posting("1"), posting("2")], T0 + timedelta(hours=8))
    assert (first.new, first.changed) == (2, 0)
    assert (again.new, again.changed, again.seen) == (0, 0, 2)
    row = job_row(admin_db, board[2], "1")
    assert row is not None
    assert row[1:3] == (T0, T0 + timedelta(hours=8))


async def test_co_ing_01_changed_content_updates_the_job_and_its_facts(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1")], T0)
    changed = await save(
        ingest_pool, board, [posting("1", "Now with Kafka.")], T0 + timedelta(hours=1)
    )
    assert changed.changed == 1
    row = job_row(admin_db, board[2], "1")
    assert row is not None
    assert row[1] == T0
    assert row[3] == "Now with Kafka."
    with psycopg.connect(admin_db) as conn:
        facts = conn.execute(
            "SELECT f.facts->'workplace'->>'value' FROM job_facts f JOIN jobs j ON j.id = f.job_id"
            " WHERE j.source = %s",
            (board[2],),
        ).fetchone()
    assert facts == ("remote",)


async def test_co_ing_03_job_missing_two_good_reads_expires_and_returns_when_seen(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    reads = [T0 + timedelta(hours=8 * n) for n in range(4)]
    await save(ingest_pool, board, [posting("1"), posting("2")], reads[0])
    await save(ingest_pool, board, [posting("1")], reads[1])
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        assert await repo.expire_missing(conn, board[0], reads[0]) == 0
    await save(ingest_pool, board, [posting("1")], reads[2])
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        assert await repo.expire_missing(conn, board[0], reads[1]) == 1
    status = job_row(admin_db, board[2], "2")
    assert status is not None
    assert status[0] == "expired"
    await save(ingest_pool, board, [posting("1"), posting("2")], reads[3])
    back = job_row(admin_db, board[2], "2")
    assert back is not None
    assert back[0] == "active"


async def test_nfr_09_private_jobs_stay_in_their_workspace(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("public-1")], T0)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        private = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES (%s, 'pasted-1', 'https://x.example/1', 'Pasted', 't', '{}', '\\x00',"
            " now(), now(), %s, %s)"
            " RETURNING id",
            (board[2], world.ravi.workspace_id, world.ravi.user_id),
        ).fetchone()
        assert private is not None
        conn.execute(
            "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
            " VALUES (%s, 1, 'x', '{}', now())",
            (private[0],),
        )

    async def visible(person_ws: UUID, user: UUID) -> tuple[int, int]:
        async with scoped_tx(app_pool, user_id=user, workspace_id=person_ws) as conn:
            jobs = await (
                await conn.execute("SELECT count(*) FROM jobs WHERE source = %s", (board[2],))
            ).fetchone()
            facts = await (
                await conn.execute(
                    "SELECT count(*) FROM job_facts WHERE job_id = %s", (private[0],)
                )
            ).fetchone()
        assert jobs is not None
        assert facts is not None
        return int(jobs[0]), int(facts[0])

    assert await visible(world.ravi.workspace_id, world.ravi.user_id) == (2, 1)
    assert await visible(world.meera.workspace_id, world.meera.user_id) == (1, 0)


async def test_nfr_09_ingest_cannot_write_private_jobs_and_the_app_cannot_write_jobs(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, world: World
) -> None:
    insert = (
        "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
        " first_seen_at, last_seen_at, owner_workspace_id)"
        " VALUES ('x', 'y', 'https://x.example', 't', 't', '{}', '\\x00', now(), now(), %s)"
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
            await conn.execute(insert, (world.ravi.workspace_id,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
        ) as conn:
            await conn.execute(insert, (None,))


async def test_c2_a_feed_job_is_saved_under_its_own_employer(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    marker = board[2]
    mixed = [
        RawJob("1", "Data Engineer", "https://x.example.com/1", "SQL.", company=f"Meera {marker}"),
        posting("2"),  # no employer of its own: the board's company
    ]
    await save(ingest_pool, board, mixed, T0)
    employer = f"Arjun Co {marker}"
    moved = RawJob("1", "Data Engineer", "https://x.example.com/1", "SQL.", company=employer)
    await save(ingest_pool, board, [moved], T0 + timedelta(hours=1))
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT j.source_job_id, c.name, f.facts->'poster_kind'->>'value' FROM jobs j"
            " JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
            " WHERE j.source = %s ORDER BY j.source_job_id",
            (marker,),
        ).fetchall()
    # A feed only names the employer: that is no proof the employer posted it itself.
    assert rows == [
        ("1", f"Arjun Co {marker}", "unknown"),
        ("2", f"Example Bank {marker}", "employer"),
    ]


async def test_c2_a_reader_can_be_told_only_the_stored_jobs_still_open(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1"), posting("2")], T0)
    with psycopg.connect(admin_db) as conn:
        conn.execute(
            "UPDATE jobs SET status = 'expired' WHERE source = %s AND source_job_id = '2'",
            (board[2],),
        )
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        every = await repo.board_job_ids(conn, board[0])
        still_open = await repo.board_job_ids(conn, board[0], open_only=True)
    assert (every, still_open) == (frozenset({"1", "2"}), frozenset({"1"}))

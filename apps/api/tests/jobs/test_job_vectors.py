"""Meaning vectors of public jobs: made in the background, made again when the text changes."""

import hashlib
import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import job_vectors
from careeros_api.platform import embed
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.worker.runner import run_once
from tests.conftest import World
from tests.jobs.test_store import new_board, posting, save

pytestmark = pytest.mark.anyio

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def fake_embed(texts: Sequence[str]) -> list[list[float]]:
    """Same words, same direction: enough to test storing and ranking without the model."""
    out = []
    for text in texts:
        v = [0.0] * embed.DIMS
        for word in text.lower().split():
            v[int(hashlib.sha256(word.encode()).hexdigest(), 16) % embed.DIMS] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        out.append([x / norm for x in v])
    return out


async def embed_all(ingest_pool: AsyncConnectionPool) -> int:
    total = 0
    while written := await job_vectors.batch(ingest_pool, fake_embed, 200):
        total += written
    return total


def vectors_of(admin_db: str, source: str) -> dict[str, tuple[str, bytes, datetime]]:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT j.source_job_id, v.model, v.content_hash, v.embedded_at"
            " FROM jobs j JOIN job_vectors v ON v.job_id = j.id WHERE j.source = %s",
            (source,),
        ).fetchall()
    return {key: (model, bytes(digest), at) for key, model, digest, at in rows}


def private_job(admin_db: str, world: World) -> UUID:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
            " content_hash, first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES ('capture', 'ravi-1', 'https://jobs.example.com/ravi', 'Analyst',"
            " 'Ravi pasted this.', '{}', '\\x00', now(), now(), %s) RETURNING id",
            (world.ravi.workspace_id,),
        ).fetchone()
    assert row is not None
    job_id: UUID = row[0]
    return job_id


async def test_b18_public_jobs_get_a_vector_and_private_jobs_never_do(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1"), posting("2")], T0)
    private = private_job(admin_db, world)
    await embed_all(ingest_pool)
    stored = vectors_of(admin_db, board[2])
    assert set(stored) == {"1", "2"}
    assert {model for model, _, _ in stored.values()} == {embed.MODEL}
    with psycopg.connect(admin_db) as conn:
        assert (
            conn.execute("SELECT 1 FROM job_vectors WHERE job_id = %s", (private,)).fetchone()
            is None
        )


async def test_b18_changed_text_is_embedded_again_and_unchanged_text_is_not(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1"), posting("2")], T0)
    await embed_all(ingest_pool)
    before = vectors_of(admin_db, board[2])
    await save(
        ingest_pool, board, [posting("1"), posting("2", "Now with Kafka.")], T0 + timedelta(hours=1)
    )
    await embed_all(ingest_pool)
    after = vectors_of(admin_db, board[2])
    assert after["1"] == before["1"]
    assert after["2"][1] != before["2"][1]
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT content_hash FROM jobs WHERE source = %s AND source_job_id = '2'", (board[2],)
        ).fetchone()
    assert row is not None
    assert bytes(row[0]) == after["2"][1]


async def test_b18_a_vector_from_another_model_is_made_again(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1")], T0)
    await embed_all(ingest_pool)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE job_vectors v SET model = 'an-older-model' FROM jobs j"
            " WHERE j.id = v.job_id AND j.source = %s",
            (board[2],),
        )
    await embed_all(ingest_pool)
    assert vectors_of(admin_db, board[2])["1"][0] == embed.MODEL


async def test_b18_text_that_changed_while_embedding_is_not_stored(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    """The vector of the old text must never be kept for the new text."""
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1")], T0)

    def edits_meanwhile(texts: Sequence[str]) -> list[list[float]]:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE jobs SET raw_text = 'New text.', content_hash = '\\x01' WHERE source = %s",
                (board[2],),
            )
        return fake_embed(texts)

    while await job_vectors.batch(ingest_pool, edits_meanwhile, 200):
        pass
    assert "1" not in vectors_of(admin_db, board[2])
    await embed_all(ingest_pool)
    assert vectors_of(admin_db, board[2])["1"][1] == b"\x01"


async def test_b18_the_app_reads_vectors_but_never_writes_them(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting("1")], T0)
    await embed_all(ingest_pool)
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT count(*) FROM job_vectors v JOIN jobs j ON j.id = v.job_id WHERE j.source = %s",
            (board[2],),
        )
        row = await cur.fetchone()
    assert row == (1,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id
        ) as conn:
            await conn.execute("DELETE FROM job_vectors")


async def test_b18_batches_continue_until_every_job_has_a_vector(
    ingest_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board = await new_board(ingest_pool)
    await save(ingest_pool, board, [posting(str(n)) for n in range(5)], T0)
    handlers = {
        job_vectors.TASK_KIND: job_vectors.make_handler(ingest_pool, queue_pool, fake_embed, 2)
    }
    assert await job_vectors.enqueue(queue_pool)
    assert not await job_vectors.enqueue(queue_pool)  # already waiting: one start, not two
    runs = 0
    while await run_once(queue_pool, handlers, "test-worker", timedelta(seconds=60)):
        runs += 1
        assert runs < 500
    assert set(vectors_of(admin_db, board[2])) == {str(n) for n in range(5)}

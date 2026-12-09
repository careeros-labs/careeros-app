"""SQL for shared jobs. Runs as careeros_ingest, which may write public jobs only."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from careeros_api.jobs.facts import RULES_VERSION, SCHEMA_VERSION, content_hash, to_facts
from careeros_api.jobs.schemas import RawJob

# Changes only when the content changed, so an unchanged job keeps its facts and first_seen_at.
_UPSERT = """
INSERT INTO jobs (board_id, company_id, source, source_job_id, url, apply_url, title, raw_text,
                  raw_json, content_hash, posted_at, first_seen_at, last_seen_at)
VALUES (%(board)s, %(company)s, %(source)s, %(id)s, %(url)s, %(apply)s, %(title)s, %(text)s,
        %(raw)s, %(hash)s, %(posted)s, %(seen)s, %(seen)s)
ON CONFLICT (source, source_job_id) WHERE owner_workspace_id IS NULL DO UPDATE
SET url = EXCLUDED.url, apply_url = EXCLUDED.apply_url, title = EXCLUDED.title,
    raw_text = EXCLUDED.raw_text, raw_json = EXCLUDED.raw_json,
    content_hash = EXCLUDED.content_hash,
    posted_at = EXCLUDED.posted_at, last_seen_at = EXCLUDED.last_seen_at, status = 'active'
WHERE jobs.content_hash <> EXCLUDED.content_hash
RETURNING id, (xmax = 0) AS inserted
"""

_FACTS = """
INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (job_id) DO UPDATE
SET schema_version = EXCLUDED.schema_version, rules_version = EXCLUDED.rules_version,
    facts = EXCLUDED.facts, enriched_at = EXCLUDED.enriched_at
"""


@dataclass(frozen=True)
class UpsertCounts:
    new: int
    changed: int
    seen: int


async def ensure_company(conn: AsyncConnection, name: str) -> UUID:
    cur = await conn.execute(
        "INSERT INTO companies (name) VALUES (%s)"
        " ON CONFLICT (lower(name)) DO UPDATE SET name = companies.name RETURNING id",
        (name.strip(),),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("company upsert returned no row")
    id_: UUID = row[0]
    return id_


async def upsert_postings(
    conn: AsyncConnection,
    board: tuple[UUID, UUID, str],
    postings: Sequence[RawJob],
    seen_at: datetime,
) -> UpsertCounts:
    """board = (board_id, company_id, source). New and changed jobs get fresh facts."""
    board_id, company_id, source = board
    new = changed = 0
    for job in postings:
        cur = await conn.execute(
            _UPSERT,
            {
                "board": board_id,
                "company": company_id,
                "source": source,
                "id": job.source_job_id,
                "url": job.url,
                "apply": job.apply_url,
                "title": job.title,
                "text": job.text,
                "raw": Jsonb(job.raw),
                "hash": content_hash(job),
                "posted": job.posted_at,
                "seen": seen_at,
            },
        )
        row = await cur.fetchone()
        if row is None:
            continue
        new, changed = (new + 1, changed) if row[1] else (new, changed + 1)
        await conn.execute(
            _FACTS, (row[0], SCHEMA_VERSION, RULES_VERSION, Jsonb(to_facts(job)), seen_at)
        )
    await conn.execute(
        "UPDATE jobs SET last_seen_at = %s, status = 'active'"
        " WHERE source = %s AND source_job_id = ANY(%s) AND owner_workspace_id IS NULL",
        (seen_at, source, [job.source_job_id for job in postings]),
    )
    return UpsertCounts(new=new, changed=changed, seen=len(postings))


async def expire_missing(
    conn: AsyncConnection, board_id: UUID, previous_ok_at: datetime | None
) -> int:
    """Expires jobs missing from this good read and the one before it (two misses in a row)."""
    if previous_ok_at is None:
        return 0
    cur = await conn.execute(
        "UPDATE jobs SET status = 'expired'"
        " WHERE board_id = %s AND status = 'active' AND last_seen_at < %s",
        (board_id, previous_ok_at),
    )
    return cur.rowcount

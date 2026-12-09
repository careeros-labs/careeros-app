"""SQL for jobs. Writing runs as careeros_ingest (public jobs only); reading as careeros_app."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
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
    cur = await conn.execute("SELECT name FROM companies WHERE id = %s", (company_id,))
    found = await cur.fetchone()
    company: str | None = found[0] if found else None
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
                "hash": content_hash(job, company),
                "posted": job.posted_at,
                "seen": seen_at,
            },
        )
        row = await cur.fetchone()
        if row is None:
            continue
        new, changed = (new + 1, changed) if row[1] else (new, changed + 1)
        await conn.execute(
            _FACTS, (row[0], SCHEMA_VERSION, RULES_VERSION, Jsonb(to_facts(job, company)), seen_at)
        )
    await mark_seen(conn, source, [job.source_job_id for job in postings], seen_at)
    return UpsertCounts(new=new, changed=changed, seen=len(postings))


async def mark_seen(
    conn: AsyncConnection, source: str, source_job_ids: Sequence[str], seen_at: datetime
) -> None:
    await conn.execute(
        "UPDATE jobs SET last_seen_at = %s, status = 'active'"
        " WHERE source = %s AND source_job_id = ANY(%s) AND owner_workspace_id IS NULL",
        (seen_at, source, list(source_job_ids)),
    )


async def board_job_ids(conn: AsyncConnection, board_id: UUID) -> frozenset[str]:
    """The jobs already stored for a board, so a paged reader re-reads only new ones."""
    cur = await conn.execute(
        "SELECT source_job_id FROM jobs WHERE board_id = %s AND owner_workspace_id IS NULL",
        (board_id,),
    )
    return frozenset(row[0] for row in await cur.fetchall())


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


# Reading jobs runs as careeros_app: row-level security shows public jobs plus the workspace's own.

_CARD_COLUMNS = """
j.id, j.title, j.status, j.url, j.apply_url, j.source, j.posted_at, j.first_seen_at,
c.id AS company_id, c.name AS company_name, coalesce(f.facts, '{}'::jsonb) AS facts, j.raw_text
"""
_FROM = """
FROM jobs j
LEFT JOIN companies c ON c.id = j.company_id
LEFT JOIN job_facts f ON f.job_id = j.id
"""


@dataclass(frozen=True)
class JobFilters:
    q: str | None = None
    location: str | None = None
    workplace: tuple[str, ...] = ()
    employment_type: tuple[str, ...] = ()
    tax_terms: tuple[str, ...] = ()
    posted_within_days: int | None = None
    seen_after: datetime | None = None  # only jobs we first saw after this time (alert digests)


def _contains(text: str) -> str:
    """A LIKE pattern for "contains text": % and _ typed by the user are plain characters."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _where(filters: JobFilters) -> tuple[sql.Composable, list[object]]:
    parts: list[sql.Composable] = [sql.SQL("j.status = 'active'")]
    params: list[object] = []
    if filters.q:
        parts.append(sql.SQL("(j.title ILIKE %s OR j.raw_text ILIKE %s)"))
        params += [_contains(filters.q)] * 2
    if filters.location:
        parts.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof("
                "f.facts->'location'->'value') = 'array' THEN f.facts->'location'->'value'"
                " ELSE '[]'::jsonb END) AS place WHERE place ILIKE %s)"
            )
        )
        params.append(_contains(filters.location))
    if filters.workplace:
        parts.append(sql.SQL("f.facts->'workplace'->>'value' = ANY(%s)"))
        params.append(list(filters.workplace))
    if filters.employment_type:
        parts.append(sql.SQL("f.facts->'employment_type'->>'value' = ANY(%s)"))
        params.append(list(filters.employment_type))
    if filters.tax_terms:
        parts.append(
            sql.SQL(
                "jsonb_typeof(f.facts->'tax_terms'->'value') = 'array'"
                " AND f.facts->'tax_terms'->'value' ?| %s"
            )
        )
        params.append(list(filters.tax_terms))
    if filters.posted_within_days:
        parts.append(
            sql.SQL("coalesce(j.posted_at, j.first_seen_at) >= now() - make_interval(days => %s)")
        )
        params.append(filters.posted_within_days)
    if filters.seen_after:
        parts.append(sql.SQL("j.first_seen_at > %s"))
        params.append(filters.seen_after)
    return sql.SQL(" AND ").join(parts), params


async def search_jobs(
    conn: AsyncConnection, filters: JobFilters, after: tuple[datetime, UUID] | None, limit: int
) -> tuple[list[dict[str, Any]], int]:
    """One page of jobs, newest first, and the total that match (approximate at scale)."""
    where, params = _where(filters)
    page_where = where
    page_params = list(params)
    if after is not None:
        page_where = sql.SQL(
            "{} AND (coalesce(j.posted_at, j.first_seen_at), j.id) < (%s, %s)"
        ).format(where)
        page_params += [after[0], after[1]]
    query = sql.SQL(
        "SELECT {cols} {frm} WHERE {where}"
        " ORDER BY coalesce(j.posted_at, j.first_seen_at) DESC, j.id DESC LIMIT %s"
    ).format(cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM), where=page_where)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, [*page_params, limit])
        rows = await cur.fetchall()
        # shortcut: an exact count is fine for thousands of jobs; switch to job_search estimates
        # (data.md §9) before the index reaches about 100,000 jobs.
        await cur.execute(
            sql.SQL("SELECT count(*) AS n {frm} WHERE {where}").format(
                frm=sql.SQL(_FROM), where=where
            ),
            params,
        )
        total = await cur.fetchone()
    return rows, int(total["n"]) if total else 0


async def get_job(conn: AsyncConnection, job_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {cols} {frm} WHERE j.id = %s").format(
                cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM)
            ),
            (job_id,),
        )
        return await cur.fetchone()


# Capture runs as careeros_app: row-level security lets it add private jobs to its own workspace.
CAPTURE_SOURCE = "capture"


async def public_job_with_link(conn: AsyncConnection, links: list[str]) -> UUID | None:
    """A public job whose page or apply link is one of these; an open one first."""
    # shortcut: no index on url yet; a scan is fine for thousands of jobs. Add one (CREATE INDEX
    # CONCURRENTLY, outside a transaction) before about 100,000 jobs.
    cur = await conn.execute(
        "SELECT id FROM jobs WHERE owner_workspace_id IS NULL"
        " AND (url = ANY(%s) OR apply_url = ANY(%s))"
        " ORDER BY status = 'active' DESC, first_seen_at LIMIT 1",
        (links, links),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def captured_job(conn: AsyncConnection, workspace_id: UUID, key: str) -> UUID | None:
    """This workspace's earlier capture of the page. Holds a lock until the transaction ends, so
    two captures of one page at once make one job."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('jobs:capture:' || %s, 0))", (key,)
    )
    cur = await conn.execute(
        "SELECT id FROM jobs WHERE owner_workspace_id = %s AND source = %s AND source_job_id = %s",
        (workspace_id, CAPTURE_SOURCE, key),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def add_private_job(
    conn: AsyncConnection,
    workspace_id: UUID,
    job: RawJob,
    facts: dict[str, Any],
    raw: dict[str, Any],
) -> UUID:
    now = datetime.now(UTC)
    cur = await conn.execute(
        "INSERT INTO jobs (source, source_job_id, url, apply_url, title, raw_text, raw_json,"
        " content_hash, posted_at, first_seen_at, last_seen_at, owner_workspace_id)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            CAPTURE_SOURCE,
            job.source_job_id,
            job.url,
            job.apply_url,
            job.title,
            job.text,
            Jsonb(raw),
            content_hash(job),
            job.posted_at,
            now,
            now,
            workspace_id,
        ),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("job insert returned no row")
    await conn.execute(
        "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
        " VALUES (%s, %s, %s, %s, %s)",
        (row[0], SCHEMA_VERSION, RULES_VERSION, Jsonb(facts), now),
    )
    job_id: UUID = row[0]
    return job_id

"""SQL for jobs. Writing runs as careeros_ingest (public jobs only); reading as careeros_app."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, get_args
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from careeros_api.jobs import place, query, requisitions
from careeros_api.jobs import quality_score as w
from careeros_api.jobs.facts import (
    RULES_VERSION,
    SCHEMA_VERSION,
    board_fields,
    content_hash,
    to_facts,
)
from careeros_api.jobs.schemas import COUNT_CAP, Pay, QualityCode, RawJob, Workplace
from careeros_api.platform import embed

# Changes only when the content changed, so an unchanged job keeps its facts and first_seen_at.
_UPSERT = """
INSERT INTO jobs (board_id, company_id, source, source_job_id, url, apply_url, title, raw_text,
                  raw_json, content_hash, posted_at, first_seen_at, last_seen_at)
VALUES (%(board)s, %(company)s, %(source)s, %(id)s, %(url)s, %(apply)s, %(title)s, %(text)s,
        %(raw)s, %(hash)s, %(posted)s, %(seen)s, %(seen)s)
ON CONFLICT (source, source_job_id) WHERE owner_workspace_id IS NULL DO UPDATE
SET company_id = EXCLUDED.company_id, url = EXCLUDED.url, apply_url = EXCLUDED.apply_url,
    title = EXCLUDED.title,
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
# A second run whose snapshot still saw the old facts finds them current here and writes nothing.
_FACTS_IF_STALE = (
    _FACTS
    + "WHERE job_facts.rules_version <> EXCLUDED.rules_version"
    + " OR job_facts.schema_version <> EXCLUDED.schema_version\n"
)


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
    """board = (board_id, company_id, source). New and changed jobs get fresh facts and are linked
    to their requisition again."""
    board_id, company_id, source = board
    cur = await conn.execute("SELECT name FROM companies WHERE id = %s", (company_id,))
    found = await cur.fetchone()
    board_company: str | None = found[0] if found else None
    employers: dict[str, UUID] = {}
    ids = [job.source_job_id for job in postings]
    # First, so a closed job that is back counts as a repost before its copies are linked.
    await _seen(conn, source, ids, seen_at)
    new = changed = 0
    touched: list[UUID] = []
    for job in postings:
        company, job_company_id = board_company, company_id
        if job.company:
            if job.company not in employers:
                employers[job.company] = await ensure_company(conn, job.company)
            company, job_company_id = job.company, employers[job.company]
        cur = await conn.execute(
            _UPSERT,
            {
                "board": board_id,
                "company": job_company_id,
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
        touched.append(row[0])
        await _write_facts(conn, row[0], job, company, seen_at)
    await _link_seen(conn, source, ids, touched)
    return UpsertCounts(new=new, changed=changed, seen=len(postings))


async def _write_facts(
    conn: AsyncConnection,
    job_id: UUID,
    job: RawJob,
    company: str | None,
    at: datetime,
    query: str = _FACTS,
) -> int:
    facts = Jsonb(to_facts(job, company))
    cur = await conn.execute(query, (job_id, SCHEMA_VERSION, RULES_VERSION, facts, at))
    return cur.rowcount


# Oldest facts first. A job another transaction holds (a board read, a second re-enrich) is
# skipped, never waited for, so two runs at once never write one job twice or deadlock.
_STALE = """
SELECT j.id, j.source_job_id, j.title, j.url, j.apply_url, j.raw_text, c.name, f.facts,
       j.company_id IS DISTINCT FROM b.company_id AS own_employer
FROM jobs j
LEFT JOIN companies c ON c.id = j.company_id
LEFT JOIN boards b ON b.id = j.board_id
LEFT JOIN job_facts f ON f.job_id = j.id
WHERE j.owner_workspace_id IS NULL
  AND (f.job_id IS NULL OR f.rules_version <> %s OR f.schema_version <> %s)
ORDER BY f.enriched_at NULLS FIRST, j.id
LIMIT %s
FOR NO KEY UPDATE OF j SKIP LOCKED
"""


async def re_enrich(conn: AsyncConnection, limit: int, at: datetime) -> int:
    """Writes the current rules' facts for up to `limit` public jobs whose facts came from older
    rules, from what is stored: no board is read again. Returns how many were written."""
    cur = await conn.execute(_STALE, (RULES_VERSION, SCHEMA_VERSION, limit))
    rows = await cur.fetchall()
    written = 0
    for job_id, key, title, url, apply_url, text, company, old, own_employer in rows:
        fields = board_fields(old or {})
        # A feed job keeps its own employer, so it is never taken as that employer's own board.
        employer = company if own_employer and company else None
        job = RawJob(key, title, url, text, apply_url, **fields, company=employer)
        written += await _write_facts(conn, job_id, job, company, at, _FACTS_IF_STALE)
    return written


@dataclass(frozen=True)
class ToEmbed:
    job_id: UUID
    content_hash: bytes
    title: str
    company: str | None
    text: str


# Newest first: those are the jobs people search. No lock: the vector is made outside any
# transaction, and save_job_vectors keeps it only if the text is still the same.
_TO_EMBED = """
SELECT j.id, j.content_hash, j.title, c.name, j.raw_text
FROM jobs j
LEFT JOIN companies c ON c.id = j.company_id
LEFT JOIN job_vectors v ON v.job_id = j.id
WHERE j.owner_workspace_id IS NULL AND j.status = 'active'
  AND (v.job_id IS NULL OR v.model <> %s OR v.content_hash <> j.content_hash)
ORDER BY j.first_seen_at DESC, j.id
LIMIT %s
"""

_SAVE_VECTOR = """
INSERT INTO job_vectors (job_id, model, content_hash, embedding, embedded_at)
SELECT j.id, %s, j.content_hash, %s::vector, %s FROM jobs j
WHERE j.id = %s AND j.content_hash = %s AND j.owner_workspace_id IS NULL
ON CONFLICT (job_id) DO UPDATE SET model = EXCLUDED.model, content_hash = EXCLUDED.content_hash,
  embedding = EXCLUDED.embedding, embedded_at = EXCLUDED.embedded_at
"""


async def jobs_to_embed(conn: AsyncConnection, model: str, limit: int) -> list[ToEmbed]:
    """Active public jobs with no vector from this model for their current text."""
    cur = await conn.execute(_TO_EMBED, (model, limit))
    return [ToEmbed(i, bytes(h), t, c, x) for i, h, t, c, x in await cur.fetchall()]


async def save_job_vectors(
    conn: AsyncConnection,
    model: str,
    jobs: Sequence[ToEmbed],
    vectors: Sequence[str],
    at: datetime,
) -> int:
    """Stores each vector (pgvector text form) unless its job's text changed meanwhile."""
    written = 0
    for job, vector in zip(jobs, vectors, strict=True):
        cur = await conn.execute(_SAVE_VECTOR, (model, vector, at, job.job_id, job.content_hash))
        written += cur.rowcount
    return written


async def mark_board_seen(conn: AsyncConnection, board_id: UUID, seen_at: datetime) -> int:
    """The board answered that nothing changed: every job it still lists was seen in this read."""
    cur = await conn.execute(
        "UPDATE jobs SET last_seen_at = %s"
        " WHERE board_id = %s AND status = 'active' AND owner_workspace_id IS NULL",
        (seen_at, board_id),
    )
    return cur.rowcount


async def mark_seen(
    conn: AsyncConnection, source: str, source_job_ids: Sequence[str], seen_at: datetime
) -> None:
    await _seen(conn, source, source_job_ids, seen_at)
    await _link_seen(conn, source, source_job_ids, [])


async def _seen(
    conn: AsyncConnection, source: str, source_job_ids: Sequence[str], seen_at: datetime
) -> None:
    """Moves last_seen_at and opens closed jobs again. A requisition whose every copy was closed
    and that comes back counts one repost."""
    ids = list(source_job_ids)
    await conn.execute(
        "UPDATE requisitions r SET repost_count = repost_count + 1"
        " WHERE r.id IN (SELECT requisition_id FROM jobs WHERE source = %s"
        "  AND source_job_id = ANY(%s) AND owner_workspace_id IS NULL AND status = 'expired')"
        " AND NOT EXISTS (SELECT 1 FROM jobs o WHERE o.requisition_id = r.id"
        "  AND o.status = 'active')",
        (source, ids),
    )
    await conn.execute(
        "UPDATE jobs SET last_seen_at = %s, status = 'active'"
        " WHERE source = %s AND source_job_id = ANY(%s) AND owner_workspace_id IS NULL",
        (seen_at, source, ids),
    )


async def _link_seen(
    conn: AsyncConnection, source: str, source_job_ids: Sequence[str], changed: list[UUID]
) -> None:
    """Links the changed jobs, and seen jobs not linked yet (saved before requisitions existed),
    oldest first."""
    cur = await conn.execute(
        "SELECT id FROM jobs WHERE source = %s AND source_job_id = ANY(%s)"
        " AND owner_workspace_id IS NULL AND (requisition_id IS NULL OR id = ANY(%s))"
        " ORDER BY first_seen_at, id",
        (source, list(source_job_ids), changed),
    )
    for (job_id,) in await cur.fetchall():
        await _link_requisition(conn, job_id)


async def _link_requisition(conn: AsyncConnection, job_id: UUID) -> UUID:
    """Puts one public job into the requisition it is proven to belong to, or a new one."""
    # shortcut: two board reads at the same moment can each start a requisition for one opening
    # (a missed link, never a wrong one); lock per proof key if that shows up.
    cur = await conn.execute(
        "SELECT j.board_id, c.name, j.url, j.apply_url, j.raw_text, j.title, j.company_id,"
        " j.first_seen_at, j.requisition_id"
        " FROM jobs j LEFT JOIN companies c ON c.id = j.company_id"
        " WHERE j.id = %s AND j.owner_workspace_id IS NULL",
        (job_id,),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("only a public job joins a requisition")
    board_id, company, url, apply_url, text, title, company_id, first_seen, current = row
    me = requisitions.Copy(board_id, requisitions.proof_keys(company, url, apply_url, text))
    # Every posting of every requisition that shares a key with me, so pick() sees my board's too.
    cur = await conn.execute(
        "SELECT o.requisition_id, o.board_id, o.proof_keys FROM jobs o"
        " WHERE o.owner_workspace_id IS NULL AND o.id <> %s AND o.requisition_id IN ("
        "  SELECT k.requisition_id FROM jobs k WHERE k.owner_workspace_id IS NULL"
        "  AND k.proof_keys && %s AND k.id <> %s)",
        (job_id, list(me.keys), job_id),
    )
    others = [(r, requisitions.Copy(b, frozenset(k or ()))) for r, b, k in await cur.fetchall()]
    chosen = requisitions.pick(me, others)
    if chosen is not None and chosen != current:
        await conn.execute(
            "UPDATE requisitions r SET first_seen_at = least(r.first_seen_at, %s),"
            " repost_count = r.repost_count + (NOT EXISTS (SELECT 1 FROM jobs o"
            "  WHERE o.requisition_id = r.id AND o.status = 'active' AND o.id <> %s))::int"
            " WHERE r.id = %s",
            (first_seen, job_id, chosen),
        )
    elif chosen is None and current is not None and not await _has_others(conn, current, job_id):
        chosen = current  # nobody else is in it: keep the id (and its dates)
    elif chosen is None:
        cur = await conn.execute(
            "INSERT INTO requisitions (company_id, title_key, first_seen_at) VALUES (%s, %s, %s)"
            " RETURNING id",
            (company_id, requisitions.norm_title(title), first_seen),
        )
        made = await cur.fetchone()
        if made is None:
            raise RuntimeError("requisition insert returned no row")
        chosen = made[0]
    await conn.execute(
        "UPDATE jobs SET requisition_id = %s, proof_keys = %s WHERE id = %s",
        (chosen, sorted(me.keys), job_id),
    )
    req_id: UUID = chosen
    return req_id


async def _has_others(conn: AsyncConnection, req_id: UUID, job_id: UUID) -> bool:
    cur = await conn.execute(
        "SELECT EXISTS (SELECT 1 FROM jobs WHERE requisition_id = %s AND id <> %s)",
        (req_id, job_id),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def board_job_ids(
    conn: AsyncConnection, board_id: UUID, with_text: bool = False, open_only: bool = False
) -> frozenset[str]:
    """The jobs already stored for a board, so a paged reader re-reads only new ones.
    with_text: only jobs that have text, so a job stored without text is read again.
    open_only: only jobs still active."""
    cur = await conn.execute(
        "SELECT source_job_id FROM jobs WHERE board_id = %s AND owner_workspace_id IS NULL"
        " AND (NOT %s OR raw_text <> '') AND (NOT %s OR status = 'active')",
        (board_id, with_text, open_only),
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
-- Only a board read moves last_seen_at: a closed or private job was not checked open.
CASE WHEN j.owner_workspace_id IS NULL AND j.status = 'active' THEN j.last_seen_at END
  AS last_seen_at,
-- A paused board is never read again: when its open job was last seen, so the card can say so.
(SELECT j.last_seen_at FROM boards b WHERE b.id = j.board_id AND b.status = 'paused'
   AND j.owner_workspace_id IS NULL AND j.status = 'active') AS unchecked_since,
c.id AS company_id, c.name AS company_name,
coalesce(f.facts, '{}'::jsonb) AS facts, j.raw_text,
j.description_words,
r.id AS requisition_id, r.first_seen_at AS requisition_first_seen_at, r.repost_count,
(SELECT count(*) FROM jobs o WHERE o.requisition_id = r.id AND o.status = 'active') AS copies,
p.reason AS passed_reason, p.note AS passed_note, p.passed_at,
(SELECT jsonb_build_object(
   'vendors', count(DISTINCT s.sender_email) FILTER (WHERE s.kind = 'vendor_requirement'),
   'vendor_names', coalesce(jsonb_agg(DISTINCT s.sender_name)
                            FILTER (WHERE s.kind = 'vendor_requirement'), '[]'),
   'first_arrived_at', min(s.arrived_at),
   'alert_only', bool_and(s.kind = 'job_alert') AND j.page_state IS DISTINCT FROM 'read',
   'page', CASE WHEN j.page_state = 'read' THEN 'read'
                WHEN j.page_state IS NOT NULL AND j.page_next_at IS NULL THEN 'not_readable' END)
 FROM mail_job_sources s WHERE s.job_id = j.id HAVING count(*) > 0) AS from_mail
"""
_FROM = """
FROM jobs j
LEFT JOIN companies c ON c.id = j.company_id
LEFT JOIN job_facts f ON f.job_id = j.id
LEFT JOIN requisitions r ON r.id = j.requisition_id
LEFT JOIN passed_jobs p ON p.job_id = j.id
"""
# For search filters, facts are read job by job (OFFSET 0 keeps the planner from turning it into a
# join): row-level security hides their statistics, so the planner guessed one row for any facts
# filter and, at a million jobs, read all jobs once per matching fact (a timeout). Read job by job,
# the search walks jobs_newest_idx and stops at its limit.
_SEARCH_FROM = _FROM.replace(
    "LEFT JOIN job_facts f ON f.job_id = j.id",
    "LEFT JOIN LATERAL (SELECT * FROM job_facts f WHERE f.job_id = j.id OFFSET 0) f ON true",
)
# Row-level security keeps only the signed-in person's own passes in passed_jobs, so the join
# above finds at most one row per job.


@dataclass(frozen=True)
class JobFilters:
    q: str | None = None
    location: str | None = None
    workplace: tuple[str, ...] = ()
    employment_type: tuple[str, ...] = ()
    tax_terms: tuple[str, ...] = ()
    level: tuple[str, ...] = ()
    posted_within_days: int | None = None
    seen_after: datetime | None = None  # only jobs we first saw after this time (alert digests)
    watches: tuple[query.Term, ...] = ()  # the person's company: and skill: watches
    only_watched: bool = False
    include_passed: bool = False  # jobs the person said are not for them
    # CO-SRCH-02 chips: each reads the JOB's own terms (CO-LEGAL-02), never who the person is.
    sponsors_visa: bool = False
    no_citizenship_required: bool = False
    hide_staffing: bool = False
    hide_ghost: bool = False
    hide_applied: bool = False  # the person's own applications past "saved"
    # The posting says so itself (jobs/audience.py): new grads, OPT/CPT, a non-profit employer.
    new_grad: bool = False
    opt_cpt_ok: bool = False
    nonprofit: bool = False
    # CO-SRCH-01: what the posting asks of you and where it is. A job whose fact is unknown stays
    # unless hide_unknown is on.
    max_years: int | None = None
    max_education: str | None = None
    no_clearance: bool = False  # a clearance the posting only prefers, or never names, stays
    company_kind: tuple[str, ...] = ()
    city: str | None = None
    state: str | None = None
    country: str | None = None
    hide_unknown: bool = False
    # Minimum pay: hides only jobs whose STATED USD hourly/yearly pay is below it (2,080 h a year).
    min_rate: Decimal | None = None
    min_rate_unit: str = "hour"
    # CO-SRCH-05: the person's saved exclude list, read as "-company:x" and "-word" would be.
    exclude_companies: tuple[str, ...] = ()
    exclude_words: tuple[str, ...] = ()
    # hide_not_open is read by the service, which turns it into exclude_ids (jobs to leave out).
    hide_not_open: bool = False
    exclude_ids: tuple[UUID, ...] = ()


_EDUCATION = ("high_school", "associate", "bachelor", "master", "doctorate")


def _fact_or_unknown(fact: str, known_sql: str, hide_unknown: bool) -> sql.Composable:
    """A job passes when its fact is known and known_sql ({} = the fact's value) holds, or the
    fact is unknown and the person did not ask to hide those. known_sql runs only for known."""
    path = sql.SQL("f.facts->{}->>'value'").format(sql.Literal(fact))
    return sql.SQL(
        "CASE WHEN coalesce({path}, 'unknown') = 'unknown' THEN {unknown} ELSE ({known}) END"
    ).format(
        path=path,
        unknown=sql.SQL("false" if hide_unknown else "true"),
        known=sql.SQL(known_sql).format(path),
    )


def _asked(filters: JobFilters) -> tuple[list[sql.Composable], list[object]]:
    """The CO-SRCH-01 filters on what a posting asks for and where it is."""
    parts: list[sql.Composable] = []
    params: list[object] = []
    hide = filters.hide_unknown
    if filters.max_years is not None:
        parts.append(_fact_or_unknown("years_experience", "({})::int <= %s", hide))
        params.append(filters.max_years)
    if filters.max_education:
        allowed = _EDUCATION[: _EDUCATION.index(filters.max_education) + 1]
        parts.append(_fact_or_unknown("education", "{} = ANY(%s)", hide))
        params.append(list(allowed))
    if filters.no_clearance:
        parts.append(sql.SQL("coalesce(f.facts->'clearance'->>'value', '') <> 'required'"))
    if filters.company_kind:
        parts.append(_fact_or_unknown("poster_kind", "{} = ANY(%s)", hide))
        params.append(list(filters.company_kind))
    for pattern in (
        place.city_pattern(filters.city) if filters.city else None,
        place.state_pattern(filters.state) if filters.state else None,
        place.country_pattern(filters.country) if filters.country else None,
    ):
        if pattern:
            parts.append(_place_matches(hide))
            params.append(pattern)
    return parts, params


def _place_matches(hide_unknown: bool) -> sql.Composable:
    places = sql.SQL("f.facts->'location'->'value'")
    return sql.SQL(
        "CASE WHEN jsonb_typeof({places}) <> 'array' THEN {unknown} ELSE EXISTS (SELECT 1"
        " FROM jsonb_array_elements_text({places}) AS place WHERE place ~* %s) END"
    ).format(places=places, unknown=sql.SQL("false" if hide_unknown else "true"))


def _contains(text: str) -> str:
    """A LIKE pattern for "contains text": % and _ typed by the user are plain characters."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _term(term: query.Term) -> tuple[sql.Composable, list[object]]:
    if term.field == "skill":
        # A whole word: "spring" finds "Spring Boot", "spr" finds nothing.
        word = re.sub(r"([\\^$.|?*+()\[\]{}])", r"\\\1", term.text)
        pattern = f"(^|[^[:alnum:]_]){word}($|[^[:alnum:]_])"
        return sql.SQL("(j.title ~* %s OR j.raw_text ~* %s)"), [pattern, pattern]
    if term.field == "title":
        return sql.SQL("j.title ILIKE %s"), [_contains(term.text)]
    if term.field == "company":
        return sql.SQL("coalesce(c.name, f.facts->'company_as_given'->>'value') ILIKE %s"), [
            _contains(term.text)
        ]
    return sql.SQL("(j.title ILIKE %s OR j.raw_text ILIKE %s)"), [_contains(term.text)] * 2


def _search_text(parsed: query.Query) -> tuple[list[sql.Composable], list[object]]:
    """Every group must match (one of its terms is enough) and no excluded term may match.
    Plain words are one text, as they were before the search language."""
    groups = ((query.Term("", parsed.text),),) if parsed.plain and parsed.groups else parsed.groups
    parts: list[sql.Composable] = []
    params: list[object] = []
    for group in groups:
        terms = [_term(t) for t in group]
        parts.append(sql.SQL("({})").format(sql.SQL(" OR ").join(t[0] for t in terms)))
        params += [p for t in terms for p in t[1]]
    for term in parsed.exclude:
        piece, piece_params = _term(term)
        # coalesce: a job with no company is not "at" the excluded company
        parts.append(sql.SQL("NOT coalesce({}, false)").format(piece))
        params += piece_params
    return parts, params


def _any_term(terms: tuple[query.Term, ...]) -> tuple[sql.Composable, list[object]]:
    """True when one of the terms matches; false when there are none."""
    if not terms:
        return sql.SQL("false"), []
    pieces = [_term(t) for t in terms]
    return sql.SQL("({})").format(sql.SQL(" OR ").join(p[0] for p in pieces)), [
        v for p in pieces for v in p[1]
    ]


def _watching(terms: tuple[query.Term, ...]) -> tuple[sql.Composable, list[object]]:
    """A `watching` column: the watched names this job matches, in watch order."""
    cases: list[sql.Composable] = []
    params: list[object] = []
    for term in terms:
        piece, piece_params = _term(term)
        cases.append(sql.SQL("CASE WHEN {} THEN %s END").format(piece))
        params += [*piece_params, term.text]
    names = sql.SQL(", ").join(cases) if cases else sql.SQL("")
    return sql.SQL("array_remove(ARRAY[{}]::text[], NULL) AS watching").format(names), params


# A paused board's job is never closed without proof; after this long unseen it leaves the lists.
PAUSED_UNSEEN = "30 days"
_NOT_STALE_ON_PAUSED = sql.SQL(
    "NOT EXISTS (SELECT 1 FROM boards b WHERE b.id = j.board_id AND b.status = 'paused'"
    " AND j.last_seen_at < now() - {}::interval)"
).format(sql.Literal(PAUSED_UNSEEN))


def _where(filters: JobFilters) -> tuple[sql.Composable, list[object]]:
    parts: list[sql.Composable] = [sql.SQL("j.status = 'active'"), _NOT_STALE_ON_PAUSED]
    params: list[object] = []
    if filters.q:
        found, found_params = _search_text(query.parse(filters.q))
        parts += found
        params += found_params
    if filters.location:
        parts.append(
            sql.SQL(
                "EXISTS (SELECT 1 FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof("
                "f.facts->'location'->'value') = 'array' THEN f.facts->'location'->'value'"
                " ELSE '[]'::jsonb END) AS place WHERE place ILIKE %s)"
            )
        )
        params.append(_contains(filters.location))
    asked, asked_params = _asked(filters)
    parts += asked
    params += asked_params
    if filters.workplace:
        parts.append(sql.SQL("f.facts->'workplace'->>'value' = ANY(%s)"))
        params.append(list(filters.workplace))
    if filters.employment_type:
        # A board field is stored as one string, types read from the text as a list; ?| finds both.
        parts.append(sql.SQL("f.facts->'employment_type'->'value' ?| %s"))
        params.append(list(filters.employment_type))
    if filters.tax_terms:
        parts.append(
            sql.SQL(
                "jsonb_typeof(f.facts->'tax_terms'->'value') = 'array'"
                " AND f.facts->'tax_terms'->'value' ?| %s"
            )
        )
        params.append(list(filters.tax_terms))
    if filters.level:
        parts.append(sql.SQL("f.facts->'level'->>'value' = ANY(%s)"))
        params.append(list(filters.level))
    if filters.posted_within_days:
        parts.append(
            sql.SQL("coalesce(j.posted_at, j.first_seen_at) >= now() - make_interval(days => %s)")
        )
        params.append(filters.posted_within_days)
    if filters.seen_after:
        parts.append(sql.SQL("j.first_seen_at > %s"))
        params.append(filters.seen_after)
    if not filters.include_passed:
        parts.append(sql.SQL("p.job_id IS NULL"))
    chips, chip_params = _chips(filters)
    return sql.SQL(" AND ").join(parts + chips), params + chip_params


# Who posted the job, as the channel split counts it: any kind of staffing go-between.
STAFFING_KINDS = ["staffing_agency", "prime_vendor", "implementation_partner", "consulting"]


def _below_floor(filters: JobFilters, rate: Decimal) -> tuple[sql.Composable, list[object]]:
    """True when the job states USD pay per hour or year whose top figure is under the floor.
    No pay, another currency or another period gives null: such a job is never "low pay"."""
    pay = sql.SQL("f.facts->'pay'->'value'")

    def figure(key: str) -> sql.Composable:  # a figure that is not a plain number reads as none
        return sql.SQL(
            "CASE WHEN {p}->>{k} ~ '^[0-9]+([.][0-9]+)?$' THEN ({p}->>{k})::numeric END"
        ).format(p=pay, k=sql.Literal(key))

    top = sql.SQL("greatest({}, {})").format(figure("max"), figure("min"))
    yearly = sql.SQL("CASE {p}->>'period' WHEN 'hour' THEN 2080 ELSE 1 END").format(p=pay)
    cond = sql.SQL(
        "CASE WHEN {p}->>'currency' = 'USD' AND {p}->>'period' IN ('hour', 'year')"
        " THEN {top} * {yearly} < %s END"
    ).format(p=pay, top=top, yearly=yearly)
    floor = rate * (2080 if filters.min_rate_unit == "hour" else 1)
    return cond, [floor]


async def count_below_floor(conn: AsyncConnection, filters: JobFilters) -> int:
    """How many of the newest COUNT_CAP jobs the other filters keep that the minimum pay hides."""
    if filters.min_rate is None:
        return 0
    where, params = _where(replace(filters, min_rate=None))
    below, below_params = _below_floor(filters, filters.min_rate)
    # Only within the newest COUNT_CAP matches, like the quality sort: a jsonb filter has no index.
    newest = _newest(where, sql.Literal(COUNT_CAP))
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT count(*) AS n {frm} WHERE j.id = ANY(ARRAY(SELECT id FROM ({newest}) n))"
                " AND coalesce({below}, false)"
            ).format(frm=sql.SQL(_SEARCH_FROM), newest=newest, below=below),
            [*params, *below_params],
        )
        row = await cur.fetchone()
    return int(row["n"]) if row else 0


def _posting_says(filters: JobFilters) -> list[sql.Composable]:
    """The chips the posting answers itself with a yes (jobs/audience.py)."""
    wanted = {
        "new_grad": filters.new_grad,
        "opt_cpt": filters.opt_cpt_ok,
        "nonprofit": filters.nonprofit,
    }
    return [
        sql.SQL("f.facts->{}->>'value' = 'yes'").format(sql.Literal(fact))
        for fact, on in wanted.items()
        if on
    ]


def _chips(filters: JobFilters) -> tuple[list[sql.Composable], list[object]]:
    parts: list[sql.Composable] = []
    params: list[object] = []
    if filters.sponsors_visa:
        parts.append(sql.SQL("f.facts->'sponsorship'->>'value' = 'offered'"))
    parts += _posting_says(filters)
    if filters.min_rate is not None:
        below, below_params = _below_floor(filters, filters.min_rate)
        parts.append(sql.SQL("NOT coalesce({}, false)").format(below))
        params += below_params
    if filters.no_citizenship_required:
        # CO-LEGAL-02: leaves out only jobs that say US citizens only. "Citizen or green card"
        # and "US person" jobs stay: a green card holder or a US person may take them.
        parts.append(sql.SQL("coalesce(f.facts->'citizenship'->>'value', 'unknown') <> 'usc'"))
    if filters.exclude_ids:
        parts.append(sql.SQL("j.id <> ALL(%s)"))
        params.append(list(filters.exclude_ids))
    if filters.hide_staffing:
        parts.append(sql.SQL("coalesce(f.facts->'poster_kind'->>'value', '') <> ALL(%s)"))
        params.append(STAFFING_KINDS)
    if filters.hide_ghost:
        parts.append(
            sql.SQL(
                "NOT coalesce(f.facts->'quality_flags' @> '[{\"code\": \"ghost_evergreen\"}]',"
                " false)"
            )
        )
    if filters.hide_applied:
        parts.append(
            sql.SQL(
                "NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id"
                " AND a.user_id = (SELECT app_user_id()) AND a.stage <> 'saved')"
            )
        )
    if filters.only_watched:
        watched, watched_params = _any_term(filters.watches)
        parts.append(watched)
        params += watched_params
    excluded = [query.Term("company", c) for c in filters.exclude_companies]
    excluded += [query.Term("", w) for w in filters.exclude_words]
    for term in excluded:
        piece, piece_params = _term(term)
        parts.append(sql.SQL("NOT coalesce({}, false)").format(piece))
        params += piece_params
    return parts, params


def _quality_sql() -> sql.Composable:
    """The SQL copy of jobs/quality_score.py over the card columns of `s`, with the same weights;
    tests/jobs/test_quality_sort.py checks it equals quality_score() on many generated jobs."""
    pay = sql.SQL("s.facts->'pay'->'value'")
    places = sql.SQL("s.facts->'location'->'value'")
    # Python's truth test on a stored amount: null, "", 0, false, [] and {} are no amount.
    some = sql.SQL(
        "coalesce({}->{} NOT IN ('null', to_jsonb(''::text), '0', 'false', jsonb_build_array(),"
        " jsonb_build_object()), false)"
    )
    parts = {
        "days": sql.SQL(
            "floor(extract(epoch FROM now() - least(coalesce(s.posted_at, s.first_seen_at),"
            " coalesce(s.requisition_first_seen_at, 'infinity'))) / 86400)"
        ),
        "flags": sql.SQL(
            "jsonb_array_elements(CASE WHEN jsonb_typeof(s.facts->'quality_flags') = 'array'"
            " THEN s.facts->'quality_flags' ELSE '[]' END)"
        ),
        "pay": pay,
        "pay_min": some.format(pay, sql.Literal("min")),
        "pay_max": some.format(pay, sql.Literal("max")),
        "places": places,
    }
    return sql.SQL(
        "greatest(0, 100"
        " + CASE WHEN {days} > {very_old_days} THEN {very_old}"
        " WHEN {days} > {old_days} THEN {old} ELSE 0 END"
        " + CASE WHEN s.requisition_id IS NULL THEN 0"
        " WHEN s.repost_count >= {often_times} THEN {often} WHEN s.repost_count > 0 THEN {reposted}"
        " ELSE 0 END"
        " + (SELECT CASE WHEN bool_or(e->>'code' = 'ghost_evergreen') THEN {always_open} ELSE 0 END"
        " + CASE WHEN bool_or(e->>'level' = 'high') THEN {scam} ELSE 0 END"
        " + {check} * count(*) FILTER (WHERE e->>'level' = 'check'"
        " AND e->>'code' <> 'ghost_evergreen')"
        " FROM {flags} e WHERE jsonb_typeof(e) = 'object' AND e->>'code' = ANY({codes})"
        " AND e->>'level' IN ('high', 'check'))"
        " + CASE WHEN jsonb_typeof({pay}) = 'object' AND ({pay_min} OR {pay_max})"
        " THEN 0 ELSE {no_pay} END"
        " + CASE WHEN (jsonb_typeof({places}) = 'array' AND {places} <> '[]')"
        " OR s.facts->'workplace'->>'value' = ANY({workplaces}) THEN 0 ELSE {no_place} END"
        " + CASE WHEN coalesce((s.from_mail->>'vendors')::int, 0) > 0"
        " AND NOT (s.company_id IS NOT NULL AND s.facts->'poster_kind'->>'value' = 'prime_vendor')"
        " THEN {two_layers}"
        " WHEN s.company_id IS NOT NULL AND s.facts->'poster_kind'->>'value' = ANY({one_kinds})"
        " THEN {one_layer}"
        " WHEN s.company_id IS NOT NULL AND s.facts->'poster_kind'->>'value' = ANY({two_kinds})"
        " THEN {two_layers} ELSE 0 END"
        " + CASE WHEN s.requisition_id IS NOT NULL AND s.copies >= {many} THEN {copies} ELSE 0 END"
        " + CASE WHEN s.description_words < {short_words} THEN {short} ELSE 0 END)"
    ).format(
        **parts,
        very_old_days=w.VERY_OLD_DAYS,
        very_old=w.VERY_OLD,
        old_days=w.OLD_DAYS,
        old=w.OLD,
        often_times=w.REPOSTED_OFTEN_TIMES,
        often=w.REPOSTED_OFTEN,
        reposted=w.REPOSTED,
        always_open=w.ALWAYS_OPEN,
        scam=w.SCAM_SIGNS,
        check=w.CHECK_SIGN,
        codes=sql.Literal(list(get_args(QualityCode))),
        no_pay=w.NO_PAY,
        workplaces=sql.Literal(list(get_args(Workplace))),
        no_place=w.NO_PLACE,
        one_kinds=sql.Literal(w.ONE_LAYER_KINDS),
        two_kinds=sql.Literal(w.TWO_LAYER_KINDS),
        one_layer=w.ONE_LAYER,
        two_layers=w.TWO_LAYERS,
        many=w.MANY_COPIES,
        copies=w.COPIES,
        short_words=w.SHORT_WORDS,
        short=w.SHORT,
    )


JobSort = Literal["newest", "quality", "match"]
NO_VECTOR = -2_000_000  # below any similarity (-1 to 1, in millionths): not compared yet, last


def _newest(where: sql.Composable, limit: sql.Composable) -> sql.Composable:
    """The ids (and dates) of the newest `limit` jobs that match, as a subquery."""
    return sql.SQL(
        "SELECT j.id, coalesce(j.posted_at, j.first_seen_at) AS at {frm} WHERE {where}"
        " ORDER BY at DESC, j.id DESC LIMIT {limit}"
    ).format(frm=sql.SQL(_SEARCH_FROM), where=where, limit=limit)


async def search_jobs(
    conn: AsyncConnection,
    filters: JobFilters,
    after: tuple[Any, ...] | None,
    limit: int,
    sort: JobSort = "newest",
    near: str | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """One page of jobs and the total that match, counted up to COUNT_CAP. newest: newest first,
    after = (date, id). quality: best quality score first, then newest, among the newest
    COUNT_CAP matches; after = (score, date, id), and each row carries its quality_score.
    match: closest to the vector `near` first (as embed.as_sql writes it), the same way, with
    match_score; jobs with no vector of the current model come last."""
    where, params = _where(filters)
    page_params = list(params)
    watching, watching_params = _watching(filters.watches)
    if sort == "match":
        if near is None:
            raise ValueError("the match sort needs a vector")
        # Cosine similarity in millionths: an integer keyset, like the quality sort's.
        keyset = sql.SQL("WHERE (q.match_score, q.sort_at, q.id) < (%s, %s, %s)")
        query = sql.SQL(
            "SELECT * FROM (SELECT s.*, coalesce(round((1 - (v.embedding <=> %s::vector))"
            " * 1000000)::int, {missing}) AS match_score FROM"
            " (SELECT {cols}, {watching}, coalesce(j.posted_at, j.first_seen_at) AS sort_at {frm}"
            " WHERE j.id = ANY(ARRAY(SELECT id FROM ({newest}) n))) s"
            " LEFT JOIN job_vectors v ON v.job_id = s.id AND v.model = %s)"
            " q {keyset} ORDER BY q.match_score DESC, q.sort_at DESC, q.id DESC LIMIT %s"
        ).format(
            missing=sql.Literal(NO_VECTOR),
            cols=sql.SQL(_CARD_COLUMNS),
            watching=watching,
            frm=sql.SQL(_FROM),
            newest=_newest(where, sql.Literal(COUNT_CAP)),
            keyset=keyset if after is not None else sql.SQL(""),
        )
        watching_params = [near, *watching_params]
        page_params += [embed.MODEL, *(after or ())]
    elif sort == "quality":
        # The score is read at query time, so a page boundary can move when a job ages a day.
        # Only the newest COUNT_CAP matches are scored: scoring every match of a broad search
        # takes seconds at a million jobs.
        keyset = sql.SQL("WHERE (q.quality_score, q.sort_at, q.id) < (%s, %s, %s)")
        query = sql.SQL(
            "SELECT * FROM (SELECT s.*, {score} AS quality_score FROM"
            " (SELECT {cols}, {watching}, coalesce(j.posted_at, j.first_seen_at) AS sort_at {frm}"
            " WHERE j.id = ANY(ARRAY(SELECT id FROM ({newest}) n))) s)"
            " q {keyset} ORDER BY q.quality_score DESC, q.sort_at DESC, q.id DESC LIMIT %s"
        ).format(
            score=_quality_sql(),
            cols=sql.SQL(_CARD_COLUMNS),
            watching=watching,
            frm=sql.SQL(_FROM),
            newest=_newest(where, sql.Literal(COUNT_CAP)),
            keyset=keyset if after is not None else sql.SQL(""),
        )
        page_params += list(after or ())
    else:
        page_where = where
        if after is not None:
            page_where = sql.SQL(
                "{} AND (coalesce(j.posted_at, j.first_seen_at), j.id) < (%s, %s)"
            ).format(where)
            page_params += [after[0], after[1]]
        # The page's ids first, then the card columns for those ids only: with the facts filters
        # it cannot estimate, the planner joined every table before the limit, reading companies
        # or all jobs once per match. An id list leaves it only a primary key lookup.
        query = sql.SQL(
            "SELECT {cols}, {watching} {frm} WHERE j.id = ANY(ARRAY(SELECT id FROM ({newest}) n))"
            " ORDER BY coalesce(j.posted_at, j.first_seen_at) DESC, j.id DESC"
        ).format(
            cols=sql.SQL(_CARD_COLUMNS),
            watching=watching,
            frm=sql.SQL(_FROM),
            newest=_newest(page_where, sql.Placeholder()),
        )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, [*watching_params, *page_params, limit])
        rows = await cur.fetchall()
        # The count stops at COUNT_CAP, newest first like the page, so it walks the same index.
        await cur.execute(
            sql.SQL("SELECT count(*) AS n FROM ({}) m").format(
                _newest(where, sql.Literal(COUNT_CAP))
            ),
            params,
        )
        total = await cur.fetchone()
    return rows, int(total["n"]) if total else 0


AUTH_FACTS = ("citizenship", "sponsorship", "clearance", "export_control", "tax_terms")


async def eligibility_facts(
    conn: AsyncConnection, filters: JobFilters
) -> list[tuple[UUID, dict[str, Any]]]:
    """Only the facts eligibility reads, for the newest COUNT_CAP matches (never more rows)."""
    where, params = _where(filters)
    keys = (*AUTH_FACTS, "employment_type")
    pairs = sql.SQL(", ").join(sql.SQL("'{0}', f.facts->'{0}'").format(sql.SQL(k)) for k in keys)
    query = sql.SQL(
        "SELECT j.id, jsonb_build_object({pairs}) {frm}"
        " WHERE j.id = ANY(ARRAY(SELECT id FROM ({newest}) n))"
    ).format(pairs=pairs, frm=sql.SQL(_SEARCH_FROM), newest=_newest(where, sql.Literal(COUNT_CAP)))
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        return [(row[0], row[1]) for row in await cur.fetchall()]


async def fresh_jobs(
    conn: AsyncConnection,
    workspace_id: UUID,
    seen_after: datetime,
    title_words: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    """Open jobs first seen after `seen_after` that the workspace has not saved and the person has
    not passed: titles with one of
    `title_words` first, then the newest."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {cols} {frm} WHERE j.status = 'active' AND j.first_seen_at > %s"
                " AND (j.owner_workspace_id IS NULL OR j.owner_workspace_id = %s)"
                " AND p.job_id IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM applications a"
                "  WHERE a.workspace_id = %s AND a.job_id = j.id)"
                # Nobody checks a paused board's jobs, so none is new today.
                " AND NOT EXISTS (SELECT 1 FROM boards b WHERE b.id = j.board_id"
                "  AND b.status = 'paused')"
                " ORDER BY j.title ILIKE ANY(%s) DESC, j.first_seen_at DESC, j.id DESC LIMIT %s"
            ).format(cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM)),
            (seen_after, workspace_id, workspace_id, [_contains(w) for w in title_words], limit),
        )
        return await cur.fetchall()


async def short_term_jobs(
    conn: AsyncConnection,
    workspace_id: UUID,
    employment_types: list[str],
    tax_terms: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    """Open jobs whose facts name one of `employment_types` or `tax_terms` and that the person has
    not passed, newest first (as in search)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {cols} {frm} WHERE j.status = 'active'"
                " AND (j.owner_workspace_id IS NULL OR j.owner_workspace_id = %s)"
                " AND p.job_id IS NULL"
                " AND (f.facts->'employment_type'->'value' ?| %s"
                "  OR (jsonb_typeof(f.facts->'tax_terms'->'value') = 'array'"
                "   AND f.facts->'tax_terms'->'value' ?| %s))"
                " ORDER BY coalesce(j.posted_at, j.first_seen_at) DESC, j.id DESC LIMIT %s"
            ).format(cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM)),
            (workspace_id, employment_types, tax_terms, limit),
        )
        return await cur.fetchall()


async def jobs_to_apply(
    conn: AsyncConnection,
    workspace_id: UUID,
    posted_after: datetime,
    title_words: list[str],
    skip_jobs: list[UUID],
    limit: int,
) -> list[dict[str, Any]]:
    """Open jobs posted (or first seen) after `posted_after` that are not in `skip_jobs` and that
    the workspace has not applied to (saved is fine), each also through another posting of the
    same opening. Same order as fresh_jobs."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {cols} {frm} WHERE j.status = 'active'"
                " AND coalesce(j.posted_at, j.first_seen_at) > %s"
                " AND (j.owner_workspace_id IS NULL OR j.owner_workspace_id = %s)"
                " AND NOT EXISTS (SELECT 1 FROM jobs s WHERE s.id = ANY(%s)"
                "  AND (s.id = j.id OR s.requisition_id = j.requisition_id))"
                " AND NOT EXISTS (SELECT 1 FROM applications a JOIN jobs aj ON aj.id = a.job_id"
                "  WHERE a.workspace_id = %s AND a.stage <> 'saved'"
                "  AND (aj.id = j.id OR aj.requisition_id = j.requisition_id))"
                " ORDER BY j.title ILIKE ANY(%s) DESC, j.first_seen_at DESC, j.id DESC LIMIT %s"
            ).format(cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM)),
            (
                posted_after,
                workspace_id,
                skip_jobs,
                workspace_id,
                [_contains(w) for w in title_words],
                limit,
            ),
        )
        return await cur.fetchall()


async def get_job(
    conn: AsyncConnection, job_id: UUID, watches: tuple[query.Term, ...] = ()
) -> dict[str, Any] | None:
    watching, watching_params = _watching(watches)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {cols}, {watching} {frm} WHERE j.id = %s").format(
                cols=sql.SQL(_CARD_COLUMNS), watching=watching, frm=sql.SQL(_FROM)
            ),
            (*watching_params, job_id),
        )
        return await cur.fetchone()


# A mail job's keys live in raw_json (a private job may not join a requisition). A mail job that
# proves two openings joins neither, as for public postings.
_SAME_OPENING = """
WITH me AS (
  SELECT id, requisition_id, CASE WHEN owner_workspace_id IS NULL THEN coalesce(proof_keys, '{}')
    ELSE ARRAY(SELECT jsonb_array_elements_text(raw_json->'opening_keys')) END AS keys
  FROM jobs WHERE id = %(job)s
), openings AS (
  SELECT requisition_id FROM me WHERE requisition_id IS NOT NULL
  UNION
  SELECT (array_agg(DISTINCT k.requisition_id))[1] FROM jobs k, me
  WHERE me.requisition_id IS NULL AND k.owner_workspace_id IS NULL AND k.proof_keys && me.keys
    AND k.requisition_id IS NOT NULL
  HAVING count(DISTINCT k.requisition_id) = 1
), postings AS (
  SELECT o.id, o.proof_keys FROM jobs o
  WHERE o.requisition_id IN (SELECT requisition_id FROM openings) AND o.status = 'active'
), wanted AS (
  SELECT keys || ARRAY(SELECT unnest(proof_keys) FROM postings) AS keys FROM me
), copies AS (
  SELECT id, 'req' AS match FROM postings
  UNION
  SELECT o.id, CASE WHEN o.raw_json->'opening_keys'
    ?| ARRAY(SELECT k FROM unnest(w.keys) k WHERE left(k, 4) = 'req ') THEN 'req' ELSE 'likely' END
  FROM jobs o, wanted w
  WHERE o.owner_workspace_id = %(ws)s AND o.source = %(mail)s
    AND o.raw_json->'opening_keys' ?| w.keys
)
SELECT o.id, copies.match,
  CASE WHEN o.owner_workspace_id IS NULL THEN 'company_site'
       WHEN s.kind = 'job_alert' THEN 'job_board' ELSE 'vendor_mail' END AS source_kind,
  coalesce(s.sender_name, c.name) AS poster, coalesce(f.facts, '{}'::jsonb) AS facts,
  coalesce(s.arrived_at, o.first_seen_at) AS first_seen_at
FROM copies JOIN jobs o ON o.id = copies.id
LEFT JOIN companies c ON c.id = o.company_id
LEFT JOIN job_facts f ON f.job_id = o.id
LEFT JOIN mail_job_sources s ON s.job_id = o.id
WHERE o.id <> %(job)s
ORDER BY 6 DESC, o.id DESC
LIMIT %(limit)s
"""


async def same_opening(
    conn: AsyncConnection, workspace_id: UUID, job_id: UUID, limit: int
) -> list[dict[str, Any]]:
    """Other copies of the job's opening this person may see, newest first: the requisition's
    postings, and the workspace's mail jobs sharing a key with the job or those postings. match is
    "req" for the same requisition or a shared "Req ID" proof, "likely" for the same title, client
    and duration only. A mail job sent by several vendors is one row per vendor."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SAME_OPENING, {"job": job_id, "ws": workspace_id, "mail": MAIL_SOURCE, "limit": limit}
        )
        return await cur.fetchall()


async def passed_jobs(
    conn: AsyncConnection, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    """The person's passed jobs, open or closed, the latest pass first."""
    where = sql.SQL("p.job_id IS NOT NULL")
    params: list[object] = []
    if after is not None:
        where = sql.SQL("p.job_id IS NOT NULL AND (p.passed_at, j.id) < (%s, %s)")
        params = [after[0], after[1]]
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {cols} {frm} WHERE {where} ORDER BY p.passed_at DESC, j.id DESC LIMIT %s"
            ).format(cols=sql.SQL(_CARD_COLUMNS), frm=sql.SQL(_FROM), where=where),
            [*params, limit],
        )
        return await cur.fetchall()


async def pass_job(
    conn: AsyncConnection,
    who: tuple[UUID, UUID],
    job_id: UUID,
    reason: str | None,
    note: str | None,
) -> bool:
    """who = (workspace_id, user_id). Passing again replaces the reason and note. False when the
    person cannot see the job."""
    workspace_id, user_id = who
    # Selecting the job (not trusting the foreign key) keeps another workspace's private job unseen.
    cur = await conn.execute(
        "INSERT INTO passed_jobs (workspace_id, user_id, job_id, reason, note)"
        " SELECT %s, %s, id, %s, %s FROM jobs WHERE id = %s"
        " ON CONFLICT (workspace_id, user_id, job_id) DO UPDATE"
        " SET reason = EXCLUDED.reason, note = EXCLUDED.note, passed_at = now()",
        (workspace_id, user_id, reason, note, job_id),
    )
    return cur.rowcount == 1


async def undo_pass(conn: AsyncConnection, who: tuple[UUID, UUID], job_id: UUID) -> bool:
    """who = (workspace_id, user_id). True when the job is visible, passed or not, so a second undo
    is fine; False when the person cannot see the job."""
    workspace_id, user_id = who
    cur = await conn.execute(
        "DELETE FROM passed_jobs WHERE workspace_id = %s AND user_id = %s AND job_id = %s",
        (workspace_id, user_id, job_id),
    )
    if cur.rowcount:
        return True
    cur = await conn.execute("SELECT 1 FROM jobs WHERE id = %s", (job_id,))
    return await cur.fetchone() is not None


# Capture runs as careeros_app: row-level security lets it add private jobs to its own workspace.
CAPTURE_SOURCE = "capture"
MAIL_SOURCE = "mail"  # a private job read from the person's own job mail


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


async def captured_job(
    conn: AsyncConnection, workspace_id: UUID, key: str, source: str = CAPTURE_SOURCE
) -> UUID | None:
    """This workspace's earlier private job with this key (a captured page, or a job from mail).
    Holds a lock until the transaction ends, so two at once make one job."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended('jobs:' || %s || ':' || %s, 0))",
        (source, key),
    )
    cur = await conn.execute(
        "SELECT id FROM jobs WHERE owner_workspace_id = %s AND source = %s AND source_job_id = %s",
        (workspace_id, source, key),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def add_private_job(
    conn: AsyncConnection,
    workspace_id: UUID,
    captured_by: UUID,
    job: RawJob,
    facts: dict[str, Any],
    raw: dict[str, Any],
    source: str = CAPTURE_SOURCE,
) -> UUID:
    now = datetime.now(UTC)
    cur = await conn.execute(
        "INSERT INTO jobs (source, source_job_id, url, apply_url, title, raw_text, raw_json,"
        " content_hash, posted_at, first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            source,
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
            captured_by,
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


async def refresh_private_job(
    conn: AsyncConnection, workspace_id: UUID, job_id: UUID, job: RawJob, facts: dict[str, Any]
) -> None:
    """New text and facts for one of the workspace's own jobs; its title and links stay."""
    await conn.execute(
        "UPDATE jobs SET raw_text = %s, content_hash = %s, posted_at = coalesce(%s, posted_at)"
        " WHERE id = %s AND owner_workspace_id = %s",
        (job.text, content_hash(job), job.posted_at, job_id, workspace_id),
    )
    await conn.execute(
        "UPDATE job_facts SET schema_version = %s, rules_version = %s, facts = %s,"
        " enriched_at = %s WHERE job_id = %s",
        (SCHEMA_VERSION, RULES_VERSION, Jsonb(facts), datetime.now(UTC), job_id),
    )


async def openings(
    conn: AsyncConnection, job_ids: Sequence[UUID]
) -> dict[UUID, requisitions.Opening]:
    """The visible jobs as the likeness scorer sees them (CO-ING-13): title, text, first place and
    stored pay. Skills are not stored per job yet, so the score leaves them out."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            # The end client is named near the top; a 400k-character posting is not read whole.
            "SELECT j.id, j.title, left(j.raw_text, 20000) AS raw_text, j.first_seen_at,"
            " c.name AS company, f.facts"
            " FROM jobs j LEFT JOIN companies c ON c.id = j.company_id"
            " LEFT JOIN job_facts f ON f.job_id = j.id WHERE j.id = ANY(%s)",
            (list(job_ids),),
        )
        rows = await cur.fetchall()
    return {
        r["id"]: requisitions.opening(
            r["company"],
            r["raw_text"] or "",
            r["title"],
            _first_place((r["facts"] or {}).get("location")),
            _stored_pay((r["facts"] or {}).get("pay")),
            (),
            r["first_seen_at"],
        )
        for r in rows
    }


def _first_place(stored: Any) -> str | None:
    value = stored.get("value") if isinstance(stored, dict) else None
    return value[0] if isinstance(value, list) and value and isinstance(value[0], str) else None


def _stored_pay(stored: Any) -> Pay | None:
    value = stored.get("value") if isinstance(stored, dict) else None
    if not isinstance(value, dict):
        return None
    low, high = value.get("min"), value.get("max")
    return Pay(
        None if low is None else Decimal(str(low)),
        None if high is None else Decimal(str(high)),
        value.get("currency"),
        str(value.get("period")),
        str(value.get("raw_text") or ""),
    )

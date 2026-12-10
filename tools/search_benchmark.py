"""Time the real job search queries on a throwaway database of FAKE jobs (book: NFR-01, NFR-03).

Makes its own database (careeros_bench_<random>) on the local test Postgres the same way the test
suite does, migrates it to head, fills it with generated jobs (fictional companies, word-salad text,
book data.md §9.4 shares: ~30% remote, ~12% C2C, 60 days of dates, 2% private jobs), then runs each
search the jobs list uses through jobs/repo.py as careeros_app (row-level security on) and prints
p50 / p95 per search, plus EXPLAIN ANALYZE of every query with --explain. Never touches real data.

Usage (from apps/api, so careeros_api is importable):
  uv run python ../../tools/search_benchmark.py --jobs 1000000 [--runs 20] [--explain] [--keep]
  uv run python ../../tools/search_benchmark.py --db careeros_bench_x   # reuse a kept database;
      it is migrated to head first, so a kept "before" database measures a new migration's "after".
Drop a kept database with: dropdb -p 5433 careeros_bench_x
"""

import argparse
import asyncio
import contextlib
import os
import statistics
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import AsyncCursor, sql
from psycopg.conninfo import make_conninfo

from careeros_api.jobs import repo
from careeros_api.jobs.repo import JobFilters
from careeros_api.platform.db import make_pool, scoped_tx
from careeros_api.settings import get_settings

API_DIR = Path.cwd()
ROLES_SQL = API_DIR.parents[1] / "infra" / "db" / "roles.sql"
ADMIN_URL = os.environ.get("CAREEROS_TEST_ADMIN_URL", "postgresql://localhost:5433/postgres")
CHUNK = 100_000

# Everything below is generated inside Postgres, so a million jobs take minutes, not hours.
FILL = """
CREATE TEMP TABLE words AS SELECT ARRAY[
 'team','build','work','with','our','you','will','and','the','for','new','data','systems','clients',
 'support','design','develop','experience','years','strong','skills','ability','product','platform',
 'services','customers','quality','review','process','tools','across','help','ensure','deliver',
 'scale','improve','own','lead','partner','business','technical','solutions','engineering','modern',
 'cloud','testing','code','reliable','secure','fast','growth','mission','benefits','office','role',
 'responsibilities','requirements','preferred','plus','knowledge','communication','projects',
 'stakeholders','agile','environment','opportunity','join','apply','today','paid','health','time',
 'learning','mentoring','culture','values','diverse','inclusive','equal','employer','salary','range',
 'location','remote','hybrid','onsite','schedule','flexible','travel','required','degree','bachelor',
 'computer','science','related','field','production','monitoring','incident','pipeline','release',
 'feature','api','service','database','performance','analysis','report','dashboard','model','users'
] AS filler, ARRAY[
 'python','java','react','typescript','golang','rust','kotlin','swift','sql','postgres','mysql',
 'mongodb','redis','kafka','spark','airflow','dbt','snowflake','databricks','aws','azure','gcp',
 'kubernetes','docker','terraform','ansible','jenkins','linux','graphql','django','flask','fastapi',
 'spring','node','angular','vue','pandas','pytorch','tensorflow','salesforce','sap','servicenow',
 'workday','tableau','powerbi','excel','scala','ruby','rails','php','dotnet','csharp','cplusplus',
 'embedded','hadoop','elasticsearch','splunk','jira','figma','selenium'
] AS skills;
-- ~1 KB paragraphs: filler words with two skills mixed in; a job's text is four of them (~4 KB).
CREATE TEMP TABLE paragraphs AS
SELECT p AS id, (SELECT string_agg(CASE WHEN g IN (40, 110) THEN w.skills[1 + floor(random() * 60)]
                 ELSE w.filler[1 + floor(random() * cardinality(w.filler))] END, ' ')
                 FROM generate_series(1, 150) g, words w WHERE p > 0) AS txt
FROM generate_series(1, 2000) p;
CREATE TEMP TABLE roles AS SELECT ARRAY['Data Engineer','Software Engineer','Java Developer',
 'Python Developer','React Developer','DevOps Engineer','Cloud Architect','QA Engineer',
 'Business Analyst','Data Analyst','Data Scientist','Salesforce Developer','SAP Consultant',
 'Product Manager','Project Manager','Scrum Master','Network Engineer','Security Analyst',
 'Site Reliability Engineer','Full Stack Developer','Mobile Developer','ML Engineer',
 'Database Administrator','ServiceNow Developer','Workday Consultant','Technical Writer',
 'Support Engineer','Solutions Architect','UX Designer','ETL Developer'] AS role,
 ARRAY['Senior','Junior','Lead','Staff','Principal',''] AS lvl,
 ARRAY['Austin, TX','Dallas, TX','New York, NY','Chicago, IL','Seattle, WA','Atlanta, GA',
 'Charlotte, NC','Phoenix, AZ','Denver, CO','Boston, MA','Toronto, ON','London, UK'] AS place;
INSERT INTO companies (name)
SELECT 'Example Co ' || lpad(i::text, 5, '0') FROM generate_series(1, 50000) i;
CREATE TEMP TABLE company_ids AS SELECT row_number() OVER (ORDER BY id) AS n, id FROM companies;
CREATE INDEX ON company_ids (n);
"""

# One chunk of jobs, requisitions and facts. %(lo)s..%(hi)s = row numbers; %(now)s = fill time.
# Every 5th job is a second copy of the job before it (same requisition); private jobs have none.
SRC = """
SELECT i, 1 + (hashint4(i) & 2147483647) %% 50000 AS co,
       (hashint4(i * 7) & 2147483647) %% 1000 AS r,
       %(now)s::timestamptz - (((hashint4(i * 3) & 2147483647) %% 86400000)::bigint
         * interval '60 ms') AS seen
FROM generate_series(%(lo)s::int, %(hi)s::int) i
"""
# Only constant SQL is put together here; values go in as parameters.
REQS = f"""
INSERT INTO requisitions (id, company_id, title_key, first_seen_at)
SELECT md5('req' || s.i)::uuid, c.id, 'job ' || s.i, s.seen
FROM ({SRC}) s JOIN company_ids c ON c.n = s.co WHERE s.i %% 5 <> 0;
"""
JOBS = f"""
INSERT INTO jobs (id, board_id, company_id, source, source_job_id, url, apply_url, title, raw_text,
                  raw_json, content_hash, posted_at, first_seen_at, last_seen_at, status,
                  owner_workspace_id, captured_by, requisition_id)
SELECT uuidv7(), NULL, c.id, CASE WHEN s.r < 20 THEN 'capture' ELSE 'bench' END, 'b' || s.i,
       'https://jobs.example.com/' || s.i, 'https://jobs.example.com/' || s.i || '/apply',
       trim(ro.lvl[1 + s.r %% 6] || ' ' || ro.role[1 + s.r %% 30]) || ' ' || s.i,
       p1.txt || E'\\n\\n' || p2.txt || E'\\n\\n' || p3.txt || E'\\n\\n' || p4.txt,
       '{{}}', '\\x00', CASE WHEN s.r %% 10 = 0 THEN NULL ELSE s.seen - interval '6 hours' END,
       s.seen, s.seen, CASE WHEN s.r %% 25 = 0 THEN 'expired' ELSE 'active' END,
       u.workspace_id, u.user_id,
       CASE WHEN s.r >= 20 THEN md5('req' || (s.i - (s.i %% 5 = 0)::int))::uuid END
FROM ({SRC}) s
JOIN company_ids c ON c.n = s.co
CROSS JOIN roles ro
JOIN paragraphs p1 ON p1.id = 1 + (hashint4(s.i * 11) & 2147483647) %% 2000
JOIN paragraphs p2 ON p2.id = 1 + (hashint4(s.i * 13) & 2147483647) %% 2000
JOIN paragraphs p3 ON p3.id = 1 + (hashint4(s.i * 17) & 2147483647) %% 2000
JOIN paragraphs p4 ON p4.id = 1 + (hashint4(s.i * 19) & 2147483647) %% 2000
LEFT JOIN LATERAL (SELECT m.workspace_id, m.user_id FROM memberships m
  ORDER BY m.workspace_id OFFSET (s.i %% %(people)s::int) LIMIT 1) u ON s.r < 20;
"""
FACTS = """
INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)
SELECT j.id, 1, 'bench', jsonb_build_object(
  'location', jsonb_build_object('value', jsonb_build_array(ro.place[1 + h %% 12])),
  'workplace', jsonb_build_object('value', (ARRAY['remote','remote','remote','hybrid','hybrid',
                'onsite','onsite','onsite','onsite',NULL])[1 + h %% 10]),
  'employment_type', jsonb_build_object('value', CASE WHEN h %% 100 < 25 THEN '["contract"]'
                WHEN h %% 100 < 30 THEN '["contract_to_hire"]' WHEN h %% 100 < 32
                THEN '["internship"]' ELSE '["full_time"]' END::jsonb),
  'tax_terms', jsonb_build_object('value', CASE WHEN h %% 100 < 12 THEN '["c2c","w2"]'
                WHEN h %% 100 < 25 THEN '["w2"]' ELSE '[]' END::jsonb),
  'level', jsonb_build_object('value', (ARRAY['senior','junior','lead','staff','principal',
                NULL])[1 + h2 %% 6]),
  'pay', CASE WHEN h %% 5 < 2 THEN jsonb_build_object('value', jsonb_build_object('min',
                40 + h %% 60, 'max', 70 + h %% 60, 'period', 'hour', 'currency', 'USD'))
                ELSE jsonb_build_object('value', NULL) END,
  'poster_kind', jsonb_build_object('value', CASE WHEN h %% 100 < 20 THEN 'staffing_agency'
                ELSE 'employer' END),
  'sponsorship', jsonb_build_object('value', CASE WHEN h %% 100 < 5 THEN 'offered'
                WHEN h %% 100 < 15 THEN 'not_offered' END),
  'citizenship', jsonb_build_object('value', CASE WHEN h %% 100 < 3 THEN 'usc' END),
  'quality_flags', CASE WHEN h %% 50 = 0 THEN
                '[{"code": "ghost_evergreen", "level": "check"}]'::jsonb ELSE '[]' END
), %(now)s
FROM (SELECT id, (hashint4(substr(source_job_id, 2)::int * 23) & 2147483647) AS h,
             (hashint4(substr(source_job_id, 2)::int * 7) & 2147483647) %% 1000 AS h2
      FROM jobs WHERE substr(source_job_id, 2)::int BETWEEN %(lo)s::int AND %(hi)s::int) j
CROSS JOIN roles ro;
"""

PEOPLE = 1000  # fake people owning the 2% private jobs; Ravi is one of them


def admin(dbname: str) -> str:
    return make_conninfo(ADMIN_URL, dbname=dbname)


def as_role(role: str, dbname: str) -> str:
    return make_conninfo(ADMIN_URL, user=role, password="", dbname=dbname)


def migrate(db: str) -> None:
    os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = as_role("careeros_migrator", db)
    get_settings.cache_clear()
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")


def create_and_fill(db: str, jobs: int) -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(hashtext('careeros_roles'))")
        conn.execute(ROLES_SQL.read_text())
        conn.execute("SELECT pg_advisory_unlock(hashtext('careeros_roles'))")
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER careeros_owner").format(sql.Identifier(db)))
    migrate(db)
    now = datetime.now(UTC)
    started = time.monotonic()
    # The admin login is a superuser: it skips row-level security, which this fake fill needs.
    with psycopg.connect(admin(db), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO users (email, name, previous_feed_visit_at)"
            " SELECT 'person' || i || '@example.com', CASE WHEN i = 1 THEN 'Ravi' ELSE 'Sam' END,"
            "  %s FROM generate_series(1, %s) i",
            (now - timedelta(days=1), PEOPLE),
        )
        conn.execute(
            "WITH w AS (INSERT INTO workspaces (kind, name)"
            "  SELECT 'personal', 'person' || i FROM generate_series(1, %s) i RETURNING id, name)"
            " INSERT INTO memberships (workspace_id, user_id, role)"
            " SELECT w.id, u.id, 'owner' FROM w JOIN users u"
            "  ON u.email = w.name || '@example.com'",
            (PEOPLE,),
        )
        conn.execute(FILL)
        for lo in range(1, jobs + 1, CHUNK):
            hi = min(lo + CHUNK - 1, jobs)
            chunk = {"lo": lo, "hi": hi, "now": now, "people": PEOPLE}
            for statement in (REQS, JOBS, FACTS):
                conn.execute(statement, chunk)
            print(f"  filled {hi:,} jobs ({time.monotonic() - started:.0f} s)", file=sys.stderr)
        ravi = ravi_scope(conn)
        # Ravi passed 200 jobs and applied to 100 (for "hide applied"), all among the newest.
        conn.execute(
            "INSERT INTO passed_jobs (workspace_id, user_id, job_id, reason)"
            " SELECT %s, %s, id, 'other' FROM jobs WHERE owner_workspace_id IS NULL"
            " ORDER BY first_seen_at DESC OFFSET 3 LIMIT 200",
            ravi,
        )
        conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id, stage, applied_at)"
            " SELECT %s, %s, id, 'applied', now() FROM jobs WHERE owner_workspace_id IS NULL"
            " ORDER BY first_seen_at DESC OFFSET 500 LIMIT 100",
            ravi,
        )
        conn.execute("VACUUM ANALYZE")
    print(f"  fill done in {time.monotonic() - started:.0f} s", file=sys.stderr)


def ravi_scope(conn: psycopg.Connection[Any]) -> tuple[Any, Any]:
    row = conn.execute(
        "SELECT m.workspace_id, m.user_id FROM memberships m JOIN users u ON u.id = m.user_id"
        " WHERE u.email = 'person1@example.com'"
    ).fetchone()
    if row is None:
        raise SystemExit("no Ravi in this database: was it filled by this tool?")
    return row[0], row[1]


def scenarios(now: datetime) -> dict[str, tuple[JobFilters, repo.JobSort]]:
    """The searches the jobs list makes, by name."""
    hide = ("Example Co 00001", "Example Co 00002", "Example Co 00003")
    return {
        "newest (default list)": (JobFilters(), "newest"),
        "keyword python": (JobFilters(q="python"), "newest"),
        "keyword two words": (JobFilters(q="data engineer"), "newest"),
        "keyword, no match": (JobFilters(q="zzqqxx"), "newest"),
        "search language": (
            JobFilters(q='title:"data" OR golang -company:"Example Co 00009"'),
            "newest",
        ),
        "location Austin": (JobFilters(location="Austin"), "newest"),
        "chips: remote + contract + c2c": (
            JobFilters(workplace=("remote",), employment_type=("contract",), tax_terms=("c2c",)),
            "newest",
        ),
        "chips #168 (all hides)": (
            JobFilters(
                no_citizenship_required=True, hide_staffing=True, hide_ghost=True, hide_applied=True
            ),
            "newest",
        ),
        "chip: sponsors visa": (JobFilters(sponsors_visa=True), "newest"),
        "posted within 1 day": (JobFilters(posted_within_days=1), "newest"),
        "hide list (3 companies, 2 words)": (
            JobFilters(exclude_companies=hide, exclude_words=("recruiter", "clearance")),
            "newest",
        ),
        "since last visit": (JobFilters(seen_after=now - timedelta(days=1)), "newest"),
        "sort=quality": (JobFilters(), "quality"),
        "sort=quality + keyword": (JobFilters(q="python"), "quality"),
    }


class Recorder:
    """Keeps every query jobs/repo.py sends, so each can be explained afterwards."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, Any]] = []
        self._execute = AsyncCursor.execute

    def __enter__(self) -> Recorder:
        original = self._execute
        calls = self.calls

        async def execute(cur: AsyncCursor[Any], query: Any, params: Any = None, **kw: Any) -> Any:
            calls.append((query, params))
            return await original(cur, query, params, **kw)

        AsyncCursor.execute = execute  # type: ignore[method-assign]
        return self

    def __exit__(self, *_: object) -> None:
        AsyncCursor.execute = self._execute  # type: ignore[method-assign]


def show(name: str, times: list[float], total: int) -> str:
    if total < 0:
        return f"{name:<34} TIMEOUT after {times[0]:,.0f} ms (the app role's statement_timeout)"
    return (
        f"{name:<34} p50 {p(times, 50):8.1f} ms   p95 {p(times, 95):8.1f} ms"
        f"   runs {len(times)}   rows {total:,}"
    )


def p(values: list[float], q: float) -> float:
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


async def bench(db: str, runs: int, budget: float, explain: bool, only: str) -> None:
    with psycopg.connect(admin(db)) as conn:
        ravi = ravi_scope(conn)
        counts = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE status = 'active'),"
            " pg_size_pretty(pg_total_relation_size('jobs')) FROM jobs"
        ).fetchone()
        job_ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM jobs WHERE owner_workspace_id IS NULL"
                " ORDER BY hashint4(hashtext(id::text)) LIMIT %s",
                (runs,),
            )
        ]
    print(f"\n{db}: {counts[0]:,} jobs ({counts[1]:,} active), jobs table + indexes {counts[2]}")
    pool = make_pool(as_role("careeros_app", db), max_size=1)
    await pool.open()
    now = datetime.now(UTC)
    results: list[tuple[str, list[float], int]] = []
    plans: list[tuple[str, str]] = []

    async def search(filters: JobFilters, sort: repo.JobSort) -> int:
        async with scoped_tx(pool, workspace_id=ravi[0], user_id=ravi[1]) as conn:
            _, total = await repo.search_jobs(conn, filters, None, 26, sort)
        return total

    async def job_page(job_id: Any) -> int:
        async with scoped_tx(pool, workspace_id=ravi[0], user_id=ravi[1]) as conn:
            await repo.get_job(conn, job_id)
            await repo.same_opening(conn, ravi[0], job_id, 20)
        return 1

    async def visit_count() -> int:
        async with scoped_tx(pool, workspace_id=ravi[0], user_id=ravi[1]) as conn:
            _, n = await repo.search_jobs(
                conn, JobFilters(seen_after=now - timedelta(days=1)), None, 0
            )
        return n

    cases: list[tuple[str, Any]] = [
        (name, lambda f=f, s=s: search(f, s)) for name, (f, s) in scenarios(now).items()
    ]
    cases.append(("visit count (since)", visit_count))
    cases.append(("job page", None))
    cases = [case for case in cases if only in case[0]]
    for name, run in cases:
        times: list[float] = []
        total = 0
        began = time.perf_counter()
        slow = False  # hit the app role's statement timeout
        for i in range(runs + 1):
            start = time.perf_counter()
            try:
                total = await (job_page(job_ids[i % len(job_ids)]) if run is None else run())
            except psycopg.errors.QueryCanceled:
                slow = True
                times = [(time.perf_counter() - start) * 1000]
                break
            if i >= 1:  # the first run warms the cache
                times.append((time.perf_counter() - start) * 1000)
            # A very slow search stops after 3 timed runs once its time budget is spent.
            if len(times) >= 3 and time.perf_counter() - began > budget:
                break
        results.append((name, times, -1 if slow else total))
        print(f"  {show(name, times, -1 if slow else total)}", flush=True)
        if explain:
            with Recorder() as rec, contextlib.suppress(psycopg.errors.QueryCanceled):
                await (job_page(job_ids[0]) if run is None else run())
            for query, params in rec.calls:
                async with scoped_tx(pool, workspace_id=ravi[0], user_id=ravi[1]) as conn:
                    text = query if isinstance(query, str) else query.as_string(conn)
                    if not text.lstrip().upper().startswith(("SELECT", "WITH")) or (
                        "set_config" in text or "FROM memberships" in text
                    ):
                        continue
                    # A search that times out is shown with the planner's guesses only.
                    how = "EXPLAIN " if slow else "EXPLAIN (ANALYZE, BUFFERS) "
                    cur = await conn.execute(sql.SQL(how) + sql.SQL(text), params)
                    plans.append((name, "\n".join(r[0] for r in await cur.fetchall())))
    await pool.close()
    print("\n| Search | p50 ms | p95 ms | runs | matching rows |\n|---|---:|---:|---:|---:|")
    for name, times, total in results:
        if total < 0:
            print(f"| {name} | timeout | timeout | 1 | ? |")
        else:
            print(
                f"| {name} | {p(times, 50):.1f} | {p(times, 95):.1f} | {len(times)} | {total:,} |"
            )
    for name, plan in plans:
        print(f"\n--- {name}\n{plan}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--jobs", type=int, default=200_000)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--db", help="reuse this kept database instead of making one")
    parser.add_argument("--keep", action="store_true", help="keep the database for another run")
    parser.add_argument("--budget", type=float, default=60, help="seconds per search, about")
    parser.add_argument("--only", default="", help="only searches whose name has this text")
    parser.add_argument("--explain", action="store_true", help="print EXPLAIN ANALYZE plans")
    args = parser.parse_args()
    db = args.db or f"careeros_bench_{uuid7().hex[-12:]}"
    if not db.startswith("careeros_bench_"):
        raise SystemExit("only a careeros_bench_* database is ever used")
    try:
        if args.db:
            migrate(db)
            with psycopg.connect(admin(db), autocommit=True) as conn:
                conn.execute("ANALYZE")
        else:
            create_and_fill(db, args.jobs)
        asyncio.run(bench(db, args.runs, args.budget, args.explain, args.only))
    finally:
        if args.keep or args.db:
            print(f"\nkept {db}", file=sys.stderr)
        else:
            with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
                conn.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db))
                )


if __name__ == "__main__":
    main()

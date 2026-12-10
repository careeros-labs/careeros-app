"""Migrations run as careeros_owner, which row security still applies to: on a table with FORCE
ROW LEVEL SECURITY it sees no rows. A foreign key validated then is checked against no rows (a
CHECK constraint is not: Postgres reads the table itself for it). These tests prove it on a fresh
database with made-up rows, and check that tools/revalidate_constraints.sql finds such a row while
changing nothing. See docs/reports/migration-blind-checks.md."""

import os
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.conninfo import make_conninfo

from careeros_api.settings import get_settings
from tests.conftest import ADMIN_URL, API_DIR, TEST_DB

SCRIPT = API_DIR.parents[1] / "tools" / "revalidate_constraints.sql"
ROUND_FKEY = "interview_rounds_application_workspace_fkey"


@contextmanager
def fresh_database() -> Generator[tuple[Config, str]]:
    """An empty database of this run, migrated by the same login as the real one."""
    db = f"{TEST_DB}_blind_{uuid7().hex[-6:]}"
    cfg = Config(str(API_DIR / "alembic.ini"))
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER careeros_owner").format(sql.Identifier(db)))
    os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = make_conninfo(
        ADMIN_URL, user="careeros_migrator", password="", dbname=db
    )
    get_settings.cache_clear()
    try:
        yield cfg, make_conninfo(ADMIN_URL, dbname=db)
    finally:
        os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = make_conninfo(
            ADMIN_URL, user="careeros_migrator", password="", dbname=TEST_DB
        )
        get_settings.cache_clear()
        with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db))
            )


def _id(conn: psycopg.Connection[Any], query: str, *args: object) -> Any:
    row = conn.execute(query, args).fetchone()
    assert row is not None
    return row[0]


def run_script(url: str) -> list[list[tuple[Any, ...]]]:
    """The owner's read-only script as he would run it (as a superuser): each result set."""
    results = []
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(SCRIPT.read_text().encode())
        while True:
            if cur.description is not None:
                results.append(cur.fetchall())
            if not cur.nextset():
                break
    return results


def test_a_foreign_key_validated_under_forced_row_security_passed_a_broken_link() -> None:
    with fresh_database() as (cfg, url):
        command.upgrade(cfg, "0017")
        with psycopg.connect(url, autocommit=True) as conn:
            home, other = (
                _id(
                    conn,
                    "INSERT INTO workspaces (kind, name) VALUES ('personal', %s) RETURNING id",
                    n,
                )
                for n in ("Ravi", "Meera")
            )
            ravi = _id(conn, "INSERT INTO users (email) VALUES ('ravi@example.com') RETURNING id")
            job = _id(
                conn,
                "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
                " content_hash, first_seen_at, last_seen_at) VALUES ('test', 'j1',"
                " 'https://jobs.example.com/1', 'Java Developer', 'x', '{}', '\\x00', now(), now())"
                " RETURNING id",
            )
            app = _id(
                conn,
                "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)"
                " RETURNING id",
                home,
                ravi,
                job,
            )
            # A round in Meera's workspace that points at Ravi's application: the link 0018 adds
            # (application_id, workspace_id) must refuse it.
            conn.execute(
                "INSERT INTO interview_rounds (workspace_id, user_id, application_id, round_type,"
                " starts_at, other_tz, private_enc) VALUES (%s, %s, %s, 'other', now(), 'UTC',"
                " '\\x00')",
                (other, ravi, app),
            )
        command.upgrade(cfg, "0019")
        with psycopg.connect(url, autocommit=True) as conn:
            valid = conn.execute(
                "SELECT convalidated FROM pg_constraint WHERE conname = %s", (ROUND_FKEY,)
            ).fetchone()
        assert valid == (True,), "0019 marked the link valid"
        links, _ = run_script(url)
    broken = {str(name): count for _, name, count in links}
    assert broken[ROUND_FKEY] == 1, "the broken round is still there, and the script finds it"
    assert {name for name, count in broken.items() if count} == {ROUND_FKEY}


def test_the_revalidate_script_finds_nothing_on_a_clean_database_and_changes_nothing(
    admin_db: str,
) -> None:
    links, not_valid = run_script(admin_db)
    assert links
    assert all(count == 0 for _, _, count in links)
    # Left NOT VALID on purpose by 0011: rows from before encryption stay plain until
    # `worker_main encrypt-existing` seals them (SQL has no key).
    assert sorted(str(name) for _, name, _ in not_valid) == [
        "profile_facts_sealed_value_is_null",
        "resumes_plain_or_sealed",
    ]
    text = SCRIPT.read_text()
    assert "BEGIN READ ONLY;" in text
    assert text.rstrip().endswith("ROLLBACK;")


def test_the_revalidate_script_refuses_a_role_that_row_security_hides_rows_from(
    admin_db: str,
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("SET ROLE careeros_owner")
        with pytest.raises(psycopg.errors.RaiseException, match="superuser or a BYPASSRLS role"):
            conn.execute(SCRIPT.read_text().encode())

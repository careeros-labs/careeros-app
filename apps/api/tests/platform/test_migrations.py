"""Migrations run from an empty database, only go forward, and create time-ordered ids."""

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.conftest import API_DIR


def test_migrations_have_exactly_one_head() -> None:
    """Two PRs can each add a migration on the same parent; each alone has one head, together two.
    Then `alembic upgrade head` fails on every database, so main must never hold two heads."""
    heads = ScriptDirectory.from_config(Config(str(API_DIR / "alembic.ini"))).get_heads()
    assert len(heads) == 1, f"alembic heads: {sorted(heads)}; add a merge migration"


def test_migrations_reach_head_from_an_empty_database(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        head = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    assert head == [
        (ScriptDirectory.from_config(Config(str(API_DIR / "alembic.ini"))).get_current_head(),)
    ]


def test_migrations_are_forward_only(admin_db: str) -> None:
    with pytest.raises(NotImplementedError):
        command.downgrade(Config(str(API_DIR / "alembic.ini")), "base")


def test_co_fnd_13_new_ids_are_uuidv7_and_sort_by_creation_time(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        ids = [
            conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('team', %s) RETURNING id", (n,)
            ).fetchone()
            for n in ("a", "b", "c")
        ]
        conn.rollback()
    values = [row[0] for row in ids if row is not None]
    assert [v.version for v in values] == [7, 7, 7]
    assert values == sorted(values)


def test_constraints_added_not_valid_are_validated_later(admin_db: str) -> None:
    names = (
        "jobs_requisition_fkey",
        "jobs_private_never_grouped",
        "interview_rounds_application_workspace_fkey",
        "contacts_source_check",
        "jobs_page_state_check",
    )
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT conname, convalidated FROM pg_constraint WHERE conname = ANY(%s)",
            (list(names),),
        ).fetchall()
    assert sorted(rows) == sorted((name, True) for name in names)


def test_status_dates_accept_cpt_kinds_and_refuse_others(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT pg_get_constraintdef(oid), convalidated FROM pg_constraint"
            " WHERE conname = 'status_dates_kind_check'"
        ).fetchone()
    assert row is not None
    assert row[1] is True
    assert all(kind in row[0] for kind in ("cpt_start", "cpt_end", "ead_end"))

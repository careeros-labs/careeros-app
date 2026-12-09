"""Migrations run from an empty database, only go forward, and create time-ordered ids."""

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.conftest import API_DIR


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

"""Each run gets a fresh database with two fictional people, Ravi and Meera.

Tests log in as careeros_app, never as the owner or a superuser, so row-level security is
really in play. Only seeding uses the admin login.
"""

import base64
import os
import secrets
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid7

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api.platform.db import make_pool
from careeros_api.settings import get_settings

API_DIR = Path(__file__).resolve().parents[1]
ROLES_SQL = API_DIR.parents[1] / "infra" / "db" / "roles.sql"
# One database per run: several chats share this Postgres; a fixed name let runs wipe each other.
TEST_DB = f"careeros_test_{uuid7().hex[-12:]}"
ADMIN_URL = os.environ.get("CAREEROS_TEST_ADMIN_URL", "postgresql://localhost:5433/postgres")
# Every test client comes from one address and the counters live for the whole run, so other
# tests get high limits; tests/platform/test_limits.py sets small ones in its own Settings.
for _limit in (
    "EMAIL_START_PER_IP",
    "EMAIL_VERIFY_PER_IP",
    "OAUTH_TOKEN_PER_IP",
    "GOOGLE_CALLBACK_PER_IP",
):
    os.environ.setdefault(f"CAREEROS_LIMIT_{_limit}", "100000")
for _limit in (
    "JOB_CAPTURE_PER_USER",
    "READS_PER_USER",
    "WRITES_PER_USER",
    "TAILORINGS_PER_DAY",
    "MAIL_SYNC_PER_USER",
):
    os.environ.setdefault(f"CAREEROS_LIMIT_{_limit}", "100000")
# The master key (KEK) for this run only: made here, so no real key is ever in code or logs.
DATA_KEY = SecretStr(base64.b64encode(secrets.token_bytes(32)).decode())
# The legal log's own key, separate from the master key, also made here for this run only.
LEGAL_LOG_KEY = SecretStr(base64.b64encode(secrets.token_bytes(32)).decode())


def as_role(role: str) -> str:
    return make_conninfo(ADMIN_URL, user=role, password="", dbname=TEST_DB)


@dataclass(frozen=True)
class Person:
    user_id: UUID
    workspace_id: UUID


@dataclass(frozen=True)
class World:
    ravi: Person
    meera: Person


def create_database(name: str) -> str:
    """An empty database made as make db makes one: owned by careeros_owner, with pgvector (not a
    trusted extension, so the superuser adds it). Returns the admin login to it."""
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE DATABASE {} OWNER careeros_owner").format(sql.Identifier(name))
        )
    url = make_conninfo(ADMIN_URL, dbname=name)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    return url


@pytest.fixture(scope="session")
def admin_db() -> Iterator[str]:
    """Create this run's database, migrate it to head, and drop it at the end."""
    db = sql.Identifier(TEST_DB)
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        # Roles are shared by every run on the server; the lock stops two runs creating one twice.
        conn.execute("SELECT pg_advisory_lock(hashtext('careeros_roles'))")
        conn.execute(ROLES_SQL.read_text())
        conn.execute("SELECT pg_advisory_unlock(hashtext('careeros_roles'))")
    create_database(TEST_DB)
    os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = as_role("careeros_migrator")
    get_settings.cache_clear()
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")
    yield make_conninfo(ADMIN_URL, dbname=TEST_DB)
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(db))


@pytest.fixture(scope="session")
def world(admin_db: str) -> World:
    """Ravi and Meera, each with a personal workspace."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        people = []
        for email, name in (("ravi@example.com", "Ravi"), ("meera@example.com", "Meera")):
            user_id = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id", (email, name)
            ).fetchone()
            ws_id = conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('personal', %s) RETURNING id", (name,)
            ).fetchone()
            assert user_id is not None
            assert ws_id is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'owner')",
                (ws_id[0], user_id[0]),
            )
            people.append(Person(user_id=user_id[0], workspace_id=ws_id[0]))
    return World(ravi=people[0], meera=people[1])


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def ingest_pool(admin_db: str) -> AsyncIterator[AsyncConnectionPool]:
    pool = make_pool(as_role("careeros_ingest"), max_size=2)
    await pool.open()
    yield pool
    await pool.close()


@pytest.fixture
async def queue_pool(admin_db: str) -> AsyncIterator[AsyncConnectionPool]:
    pool = make_pool(as_role("careeros_queue"), max_size=2)
    await pool.open()
    yield pool
    await pool.close()


@pytest.fixture
async def app_pool(admin_db: str) -> AsyncIterator[AsyncConnectionPool]:
    """Pool size 1, so a second transaction always reuses the first one's connection."""
    pool = make_pool(as_role("careeros_app"), max_size=1)
    await pool.open()
    yield pool
    await pool.close()

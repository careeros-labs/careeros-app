"""CO-PRIV-04: every shredded key is written down in key_shreds, in the main database, so a restore
can shred it again in an older keys file (docs/decisions/keys-out-of-backups.md). Fictional
people."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from alembic import command
from alembic.script import ScriptDirectory
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform import crypto
from careeros_api.platform.db import scoped_tx
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY
from tests.platform.test_blind_migration_checks import fresh_database

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))


def person(conn: psycopg.Connection[Any]) -> UUID:
    row = conn.execute(
        "INSERT INTO users (email, name) VALUES (%s, 'Shred') RETURNING id",
        (f"shred.{uuid7().hex}@example.com",),
    ).fetchone()
    assert row is not None
    return UUID(str(row[0]))


async def test_co_priv_04_a_shred_is_written_down_and_outlives_the_erase(
    admin_db: str, app_pool: AsyncConnectionPool
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        user_id = person(conn)
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
        await crypto.data_key(conn, KEK, user_id)
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
        assert await crypto.shred(conn, user_id) is True
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
        assert await crypto.shred(conn, user_id) is False  # already gone: written down once
    with psycopg.connect(admin_db, autocommit=True) as conn:
        rows = conn.execute("SELECT count(*) FROM key_shreds WHERE user_id = %s", (user_id,))
        assert rows.fetchone() == (1,)
        # The account erase deletes the person; user_keys cascades, the shred record must not.
        conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
        rows = conn.execute("SELECT count(*) FROM key_shreds WHERE user_id = %s", (user_id,))
        assert rows.fetchone() == (1,)


@pytest.mark.parametrize(
    "change", ["UPDATE key_shreds SET shredded_at = now()", "DELETE FROM key_shreds"]
)
async def test_co_priv_04_the_app_can_never_change_or_remove_a_shred_record(
    admin_db: str, app_pool: AsyncConnectionPool, change: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        user_id = person(conn)
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
        await crypto.data_key(conn, KEK, user_id)
        await crypto.shred(conn, user_id)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=user_id, workspace_id=None) as conn:
            await conn.execute(f"{change} WHERE user_id = %s", (user_id,))


def test_co_priv_04_the_migration_writes_down_keys_shredded_before_it() -> None:
    """user_keys forces row security, so a blind copy would find no tombstone (review, 10 Dec)."""
    with fresh_database() as (cfg, url):
        before = ScriptDirectory.from_config(cfg).get_revision("0177").down_revision
        assert isinstance(before, str)
        command.upgrade(cfg, before)
        with psycopg.connect(url, autocommit=True) as conn:
            shredded, kept = person(conn), person(conn)
            conn.execute(
                "INSERT INTO user_keys (user_id, dek_wrapped, kek_id, destroyed_at)"
                " VALUES (%s, NULL, 'k', '2026-12-01T10:00:00Z'), (%s, '\\x01', 'k', NULL)",
                (shredded, kept),
            )
        command.upgrade(cfg, "0177")
        with psycopg.connect(url, autocommit=True) as conn:
            rows = conn.execute("SELECT user_id, shredded_at FROM key_shreds").fetchall()
            forced = conn.execute(
                "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'user_keys'"
            ).fetchone()
    assert rows == [(shredded, datetime(2026, 12, 1, 10, tzinfo=UTC))]  # any session time zone
    assert forced == (True,)  # row security is forced again after the copy

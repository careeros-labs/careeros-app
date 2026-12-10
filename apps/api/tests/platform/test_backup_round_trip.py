"""CO-PRIV-04 on a real database: back up the way infra/backup.sh does, restore into a scratch
database, and check that a shredded person's data does not open while another person's does
(docs/decisions/keys-out-of-backups.md). Needs pg_dump, pg_restore and psql 18. Fictional people."""

import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from alembic import command
from psycopg import sql
from psycopg.conninfo import make_conninfo

from careeros_api.platform import crypto
from careeros_api.settings import Settings
from tests.conftest import ADMIN_URL, API_DIR, DATA_KEY, TEST_DB
from tests.platform.test_blind_migration_checks import fresh_database

pytestmark = pytest.mark.anyio

KEK = crypto.load_kek(Settings(data_key=DATA_KEY))
INFRA = API_DIR.parents[1] / "infra"
# The same arguments as infra/backup.sh (the first test holds the two in step).
MAIN = ["-Fc", "--exclude-table-data=user_keys"]
KEYS = ["-Fc", "--data-only", "-t", "user_keys"]
AD = b"careeros|test|work status"


def pg_tool(name: str) -> str:
    """The version 18 tool: an older pg_dump cannot read a Postgres 18 server."""
    for path in (
        shutil.which(name),
        f"/opt/homebrew/opt/postgresql@18/bin/{name}",
        f"/usr/lib/postgresql/18/bin/{name}",
    ):
        if path and Path(path).exists():
            version = subprocess.run([path, "--version"], capture_output=True, text=True)  # noqa: S603
            if " 18." in version.stdout:
                return path
    pytest.fail(
        f"{name} 18 is needed: brew install postgresql@18 (CI installs postgresql-client-18)"
    )


def run(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    # Runs the Postgres tools and our own restore script with fixed arguments; no outside input.
    return subprocess.run(args, capture_output=True, check=False, env=env)  # noqa: S603


def dump(url: str, args: list[str]) -> bytes:
    done = run(pg_tool("pg_dump"), *args, "-d", url)
    assert done.returncode == 0, done.stderr
    return done.stdout


# As docs/deploy.md restores them: a keys file newer than the main file can hold keys of people
# the main file does not have, so its rows skip the foreign key check (restore-keys.sh then
# removes those keys).
RESTORE_MAIN = ["--single-transaction"]
RESTORE_KEYS = ["--data-only", "--disable-triggers", "--single-transaction"]


def restore(url: str, file: bytes, tmp: Path, args: list[str]) -> None:
    path = tmp / f"{uuid7().hex}.dump"
    path.write_bytes(file)
    done = run(pg_tool("pg_restore"), *args, "-d", url, str(path))
    assert done.returncode == 0, done.stderr


def replay(url: str) -> subprocess.CompletedProcess[bytes]:
    psql_dir = str(Path(pg_tool("psql")).parent)
    env = {**os.environ, "PATH": f"{psql_dir}:{os.environ['PATH']}"}
    return run(str(INFRA / "restore-keys.sh"), url, env=env)


@contextmanager
def scratch() -> Iterator[str]:
    db = f"{TEST_DB}_restore_{uuid7().hex[-6:]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER careeros_owner").format(sql.Identifier(db)))
    try:
        yield make_conninfo(ADMIN_URL, dbname=db)
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db))
            )


async def opens(url: str, user_id: UUID, sealed: bytes) -> bytes:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        return crypto.unseal(await crypto.data_key(conn, KEK, user_id), sealed, AD)


async def key_rows(url: str, user_id: UUID) -> list[tuple[bytes | None]]:
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        cur = await conn.execute("SELECT dek_wrapped FROM user_keys WHERE user_id = %s", (user_id,))
        return await cur.fetchall()


def test_co_priv_04_the_test_dumps_and_restores_like_the_backup_and_the_guide() -> None:
    script = (INFRA / "backup.sh").read_text()
    assert " ".join(MAIN) in script
    assert " ".join(KEYS) in script
    guide = (API_DIR.parents[1] / "docs" / "deploy.md").read_text()
    assert " ".join(RESTORE_KEYS) in guide


async def test_co_priv_04_someone_who_signed_up_after_the_main_file_breaks_no_restore(
    tmp_path: Path,
) -> None:
    """The keys file is newer than the main file (weekly main + newest keys): it holds the key of
    a person the main file does not have. The restore still works for everyone else (review)."""
    with fresh_database() as (cfg, url):
        command.upgrade(cfg, "head")
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            old, sealed = await sign_up(conn, "Old")
            main = dump(url, MAIN)
            new, _ = await sign_up(conn, "New")
        keys = dump(url, KEYS)
    with scratch() as back:
        restore(back, main, tmp_path, RESTORE_MAIN)
        restore(back, keys, tmp_path, RESTORE_KEYS)
        done = replay(back)
        assert done.returncode == 0, done.stderr
        assert "keys without a person removed: 1" in done.stdout.decode()
        assert await opens(back, old, sealed) == b"green card"
        assert await key_rows(back, new) == []


async def sign_up(conn: psycopg.AsyncConnection[Any], name: str) -> tuple[UUID, bytes]:
    cur = await conn.execute(
        "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id",
        (f"{name.lower()}.{uuid7().hex}@example.com", name),
    )
    row = await cur.fetchone()
    assert row is not None
    user_id = UUID(str(row[0]))
    return user_id, crypto.seal(await crypto.data_key(conn, KEK, user_id), b"green card", AD)


async def test_co_priv_04_a_restore_never_opens_a_shredded_persons_data(tmp_path: Path) -> None:
    with fresh_database() as (cfg, url):
        command.upgrade(cfg, "head")
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            ids = []
            for name in ("Amara", "Bodhi"):
                cur = await conn.execute(
                    "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id",
                    (f"{name.lower()}.{uuid7().hex}@example.com", name),
                )
                row = await cur.fetchone()
                assert row is not None
                ids.append(UUID(str(row[0])))
            amara, bodhi = ids
            sealed = {
                who: crypto.seal(await crypto.data_key(conn, KEK, who), b"green card", AD)
                for who in ids
            }
            keys_before = dump(url, KEYS)  # a keys file from before the deletion
            assert await crypto.shred(conn, amara) is True
        main_after, keys_after = dump(url, MAIN), dump(url, KEYS)

    with scratch() as only_main:  # the main file holds ciphertext and no key at all
        restore(only_main, main_after, tmp_path, RESTORE_MAIN)
        assert await key_rows(only_main, amara) == []
        assert await key_rows(only_main, bodhi) == []

    for keys, shredded_again in ((keys_before, 1), (keys_after, 0)):
        with scratch() as back:
            restore(back, main_after, tmp_path, RESTORE_MAIN)
            restore(back, keys, tmp_path, RESTORE_KEYS)
            done = replay(back)
            assert done.returncode == 0, done.stderr
            assert f"keys shredded again: {shredded_again}" in done.stdout.decode()
            assert "keys without a person removed: 0" in done.stdout.decode()
            with pytest.raises(crypto.KeyDestroyedError):
                await opens(back, amara, sealed[amara])
            assert await opens(back, bodhi, sealed[bodhi]) == b"green card"


def test_co_priv_04_the_replay_refuses_a_role_that_cannot_see_the_keys() -> None:
    """Row security would hide every key from another role: the update would change nothing and
    say nothing. The script stops instead."""
    with scratch() as back:
        done = replay(make_conninfo(back, user="careeros_app", password=""))
    assert done.returncode != 0
    assert b"superuser" in done.stderr


def test_co_priv_04_the_replay_needs_a_database_url() -> None:
    done = replay("")
    assert done.returncode != 0
    assert b"no default" in done.stderr

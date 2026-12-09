"""H7 / CO-FND-01: one user never sees another user's data, even when the code forgets a WHERE."""

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from tests.conftest import World

pytestmark = pytest.mark.anyio

TABLES = ("users", "workspaces", "memberships")


async def count(pool: AsyncConnectionPool, table: str, person: object = None) -> int:
    user_id = getattr(person, "user_id", None)
    workspace_id = getattr(person, "workspace_id", None)
    async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
        cur = await conn.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 - fixed table names
        row = await cur.fetchone()
    assert row is not None
    return int(row[0])


async def test_co_fnd_01_app_role_sees_zero_rows_of_other_workspace(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    async with scoped_tx(
        app_pool, user_id=world.meera.user_id, workspace_id=world.meera.workspace_id
    ) as conn:
        cur = await conn.execute(
            "SELECT count(*) FROM memberships WHERE workspace_id = %s", (world.ravi.workspace_id,)
        )
        assert await cur.fetchone() == (0,)


async def test_co_fnd_01_forgotten_where_still_isolated(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    for table in TABLES:
        assert await count(app_pool, table, world.ravi) == 1, table


async def test_co_fnd_01_unset_scope_gives_zero_rows_not_error(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    for table in TABLES:
        assert await count(app_pool, table) == 0, table


async def test_nfr_09_scope_does_not_leak_to_next_transaction_on_same_connection(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    assert await count(app_pool, "users", world.ravi) == 1
    assert await count(app_pool, "users") == 0


async def test_co_fnd_01_cannot_write_into_other_workspace(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(
            app_pool, user_id=world.meera.user_id, workspace_id=world.meera.workspace_id
        ) as conn:
            await conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
                (world.ravi.workspace_id, world.meera.user_id),
            )

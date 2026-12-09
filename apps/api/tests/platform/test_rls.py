"""One user never sees or changes another user's data, even when a query forgets its WHERE."""

import psycopg
import pytest
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from tests.conftest import Person, World

pytestmark = pytest.mark.anyio

TABLES = ("users", "workspaces", "memberships")


async def count(pool: AsyncConnectionPool, table: str, person: Person | None = None) -> int:
    async with scoped_tx(
        pool,
        user_id=person.user_id if person else None,
        workspace_id=person.workspace_id if person else None,
    ) as conn:
        cur = await conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table)))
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


async def test_h7_non_member_cannot_enter_a_workspace(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    with pytest.raises(NotFoundError):
        async with scoped_tx(
            app_pool, user_id=world.meera.user_id, workspace_id=world.ravi.workspace_id
        ):
            pass


async def test_h7_workspace_scope_needs_a_user(app_pool: AsyncConnectionPool, world: World) -> None:
    with pytest.raises(ValueError, match="needs the user"):
        async with scoped_tx(app_pool, user_id=None, workspace_id=world.ravi.workspace_id):
            pass


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE users SET role = 'admin' WHERE id = %(user)s",
        "UPDATE users SET email = 'x@example.com' WHERE id = %(user)s",
        "UPDATE memberships SET role = 'owner' WHERE user_id = %(user)s",
        "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%(ws)s, %(user)s, 'member')",
    ],
)
async def test_h7_app_cannot_raise_its_own_powers(
    app_pool: AsyncConnectionPool, world: World, statement: str
) -> None:
    ravi = world.ravi
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute(statement, {"user": ravi.user_id, "ws": ravi.workspace_id})


async def test_app_can_update_own_profile_columns(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=None) as conn:
        cur = await conn.execute(
            "UPDATE users SET name = 'Ravi K' WHERE id = %s RETURNING name", (ravi.user_id,)
        )
        assert await cur.fetchone() == ("Ravi K",)
        await conn.execute("UPDATE users SET name = 'Ravi' WHERE id = %s", (ravi.user_id,))

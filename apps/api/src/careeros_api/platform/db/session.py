from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.errors import NotFoundError

_SET_SCOPE = "select set_config('app.user_id', %s, true), set_config('app.workspace_id', %s, true)"
_IS_MEMBER = "SELECT 1 FROM memberships WHERE workspace_id = %s AND user_id = %s"


@asynccontextmanager
async def scoped_tx(
    pool: AsyncConnectionPool,
    *,
    user_id: UUID | None,
    workspace_id: UUID | None,
) -> AsyncIterator[AsyncConnection]:
    """A transaction that row-level security limits to this user and workspace.

    set_config(..., true) is transaction-local, so the scope never leaks to the next request on the
    same pooled connection. Only members may enter a workspace; anyone else gets NotFoundError.
    """
    if workspace_id is not None and user_id is None:
        raise ValueError("A workspace scope needs the user whose membership allows it.")
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(_SET_SCOPE, (_text(user_id), _text(workspace_id)))
        if workspace_id is not None:
            cur = await conn.execute(_IS_MEMBER, (workspace_id, user_id))
            if await cur.fetchone() is None:
                raise NotFoundError
        yield conn


def _text(value: UUID | None) -> str:
    return "" if value is None else str(value)


@asynccontextmanager
async def system_tx(
    pool: AsyncConnectionPool, *, workspace_id: UUID | None
) -> AsyncIterator[AsyncConnection]:
    """A transaction for a background task our own code queued for a workspace, with no user.

    There is no membership check because no person asked for it; never use this for a request.
    """
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(_SET_SCOPE, ("", _text(workspace_id)))
        yield conn

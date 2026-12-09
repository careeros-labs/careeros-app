from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

_SET_SCOPE = "select set_config('app.user_id', %s, true), set_config('app.workspace_id', %s, true)"


@asynccontextmanager
async def scoped_tx(
    pool: AsyncConnectionPool,
    *,
    user_id: UUID | None,
    workspace_id: UUID | None,
) -> AsyncIterator[AsyncConnection]:
    """One transaction that row-level security limits to this user and workspace.

    The settings are transaction-local (`true`), so they vanish at commit and never leak to the next
    request that reuses the pooled connection. None means "not set": RLS then returns zero rows.
    """
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(_SET_SCOPE, (_text(user_id), _text(workspace_id)))
        yield conn


def _text(value: UUID | None) -> str:
    return "" if value is None else str(value)

"""What CareerOS remembers: rules learned from the person's edits, which they read, edit and
delete. With learning off, nothing new is kept."""

from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.memories import repo
from careeros_api.memories.schemas import MemoriesOut, MemoryIn, MemoryOut, MemorySettings
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError


async def remember(
    pool: AsyncConnectionPool, who: Principal, text: str, source: str
) -> UUID | None:
    """Keeps one learned rule and says where it came from. None when learning is off."""
    # Within the table's limits (500 and 200), so a long rule never fails the save.
    text, source = text.strip()[:500], source.strip()[:200]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.learning(conn, who.workspace_id, who.user_id):
            return None
        return await repo.insert(conn, who.workspace_id, who.user_id, text, source)


async def list_memories(pool: AsyncConnectionPool, who: Principal) -> MemoriesOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.items(conn, who.workspace_id, who.user_id)
        on = await repo.learning(conn, who.workspace_id, who.user_id)
    return MemoriesOut(items=[MemoryOut(**row) for row in rows], learn_from_edits=on)


async def change(
    pool: AsyncConnectionPool, who: Principal, memory_id: UUID, body: MemoryIn
) -> MemoryOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.update(conn, who.workspace_id, who.user_id, memory_id, body.text)
    if row is None:
        raise NotFoundError
    return MemoryOut(**row)


async def remove(pool: AsyncConnectionPool, who: Principal, memory_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete(conn, who.workspace_id, who.user_id, memory_id):
            raise NotFoundError


async def put_settings(
    pool: AsyncConnectionPool, who: Principal, body: MemorySettings
) -> MemorySettings:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.set_learning(conn, who.workspace_id, who.user_id, body.learn_from_edits)
    return body


async def export_memories(pool: AsyncConnectionPool, who: Principal) -> dict[str, Any]:
    return (await list_memories(pool, who)).model_dump(mode="json")

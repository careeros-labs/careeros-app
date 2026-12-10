"""The private journal. Ported from careeros careeros/web/pages/career_tools.py (private journal:
no AI, no scoring; the words stay the writer's own). Each entry is sealed with its writer's data
key, bound to its row, so it opens only for that person and only in that row."""

from typing import Any
from uuid import UUID, uuid7

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.journal import repo
from careeros_api.journal.schemas import JournalEntryIn, JournalEntryOut, JournalListOut
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor


async def add(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: JournalEntryIn
) -> JournalEntryOut:
    entry_id = uuid7()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        sealed = crypto.seal(dek, body.text.encode(), _ad(who, entry_id))
        row = await repo.insert(conn, entry_id, who.workspace_id, who.user_id, sealed)
    return _out(dek, who, row)


async def list_entries(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, cursor: str | None, limit: int
) -> JournalListOut:
    """The writer's entries, newest first."""
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.page(conn, who.workspace_id, who.user_id, after, limit + 1)
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
    shown = rows[:limit]
    last = shown[-1] if len(rows) > limit else None
    return JournalListOut(
        items=[_out(dek, who, row) for row in shown],
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


async def change(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, entry_id: UUID, body: JournalEntryIn
) -> JournalEntryOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        sealed = crypto.seal(dek, body.text.encode(), _ad(who, entry_id))
        row = await repo.update(conn, who.workspace_id, who.user_id, entry_id, sealed)
    if row is None:
        raise NotFoundError
    return _out(dek, who, row)


async def remove(pool: AsyncConnectionPool, who: Principal, entry_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete(conn, who.workspace_id, who.user_id, entry_id):
            raise NotFoundError


def _out(dek: bytes, who: Principal, row: dict[str, Any]) -> JournalEntryOut:
    text = crypto.unseal(dek, row["text_enc"], _ad(who, row["id"])).decode()
    return JournalEntryOut(
        id=row["id"], text=text, created_at=row["created_at"], updated_at=row["updated_at"]
    )


def _ad(who: Principal, entry_id: UUID) -> bytes:
    return crypto.bound_to("journal_entries", "text_enc", who.workspace_id, who.user_id, entry_id)

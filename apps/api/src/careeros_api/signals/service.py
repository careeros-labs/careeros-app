"""Hiring signals a person notes themselves (only their own rows, ever: H7), and the public
award list."""

from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.signals import awards
from careeros_api.signals.schemas import (
    HiringSignalIn,
    HiringSignalListOut,
    HiringSignalOut,
    SignalKind,
)


async def list_signals(
    pool: AsyncConnectionPool,
    who: Principal,
    kind: SignalKind | None,
    limit: int,
    cursor: str | None,
) -> HiringSignalListOut:
    """Newest first, one kind at a time (never mixed); without a kind, the ones you noted."""
    if kind == "award":
        return await awards.list_awards(pool, who, limit, cursor)
    after = read_cursor(cursor) if cursor else None
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT id, company, summary, source_url, happened_on, created_at FROM hiring_signals"
            " WHERE workspace_id = %s AND user_id = %s"
            " AND (%s::timestamptz IS NULL OR (created_at, id) < (%s, %s))"
            " ORDER BY created_at DESC, id DESC LIMIT %s",
            (
                who.workspace_id,
                who.user_id,
                after and after[0],
                after and after[0],
                after and after[1],
                limit + 1,
            ),
        )
        rows = await cur.fetchall()
    items = [_out(row) for row in rows[:limit]]
    more = len(rows) > limit
    last = items[-1] if items else None
    return HiringSignalListOut(
        items=items,
        next_cursor=write_cursor(last.created_at, last.id) if more and last else None,
    )


async def create(
    pool: AsyncConnectionPool, who: Principal, body: HiringSignalIn
) -> HiringSignalOut:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "INSERT INTO hiring_signals (workspace_id, user_id, company, summary, source_url,"
            " happened_on) VALUES (%s, %s, %s, %s, %s, %s)"
            " RETURNING id, company, summary, source_url, happened_on, created_at",
            (
                who.workspace_id,
                who.user_id,
                body.company,
                body.summary,
                body.source_url,
                body.happened_on,
            ),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("signal insert returned no row")
    return _out(row)


async def delete(pool: AsyncConnectionPool, who: Principal, signal_id: UUID) -> None:
    """Only your own; an award signal or another person's is not found."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        gone = await conn.execute(
            "DELETE FROM hiring_signals WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, signal_id),
        )
    if gone.rowcount == 0:
        raise NotFoundError


async def export_signals(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = await list_signals(pool, who, "mine", 100, cursor)
        found += [signal.model_dump(mode="json") for signal in page.items]
        if page.next_cursor is None:
            return found
        cursor = page.next_cursor


def _out(row: dict[str, Any]) -> HiringSignalOut:
    return HiringSignalOut(**row, kind="mine", amount_usd=None)

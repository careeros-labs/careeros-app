"""Contact support, the person's side: their own tickets only, ever (H7). Text is never logged."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.support_tickets.schemas import (
    BarrierReportIn,
    SupportReplyIn,
    SupportReplyOut,
    SupportTicketDetailOut,
    SupportTicketIn,
    SupportTicketListOut,
    SupportTicketOut,
)

_TICKET = sql.SQL("id, question, page, record_ids, state, kind, created_at, updated_at")
_REPLY = sql.SQL("id, from_team, body, created_at")


async def list_tickets(
    pool: AsyncConnectionPool, who: Principal, limit: int, cursor: str | None
) -> SupportTicketListOut:
    after = read_cursor(cursor) if cursor else None
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            sql.SQL(
                "SELECT {} FROM support_tickets WHERE workspace_id = %s AND user_id = %s"
                " AND (%s::timestamptz IS NULL OR (created_at, id) < (%s, %s))"
                " ORDER BY created_at DESC, id DESC LIMIT %s"
            ).format(_TICKET),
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
    items = [SupportTicketOut(**row) for row in rows[:limit]]
    last = items[-1] if items and len(rows) > limit else None
    return SupportTicketListOut(
        items=items, next_cursor=write_cursor(last.created_at, last.id) if last else None
    )


async def create(
    pool: AsyncConnectionPool, who: Principal, body: SupportTicketIn
) -> SupportTicketOut:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            sql.SQL(
                "INSERT INTO support_tickets"
                " (workspace_id, user_id, question, page, record_ids, kind)"
                " VALUES (%s, %s, %s, %s, %s, %s) RETURNING {}"
            ).format(_TICKET),
            (who.workspace_id, who.user_id, body.question, body.page, body.record_ids, body.kind),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("ticket insert returned no row")
    return SupportTicketOut(**row)


async def get(pool: AsyncConnectionPool, who: Principal, ticket_id: UUID) -> SupportTicketDetailOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _detail(conn, ticket_id)


async def add_reply(
    pool: AsyncConnectionPool, who: Principal, ticket_id: UUID, body: SupportReplyIn
) -> SupportReplyOut:
    """Puts the ticket back with the team, also a solved one."""
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "UPDATE support_tickets SET state = 'waiting_on_team', updated_at = now()"
            " WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, ticket_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError
        await cur.execute(
            sql.SQL(
                "INSERT INTO support_ticket_replies (ticket_id, workspace_id, user_id, body)"
                " VALUES (%s, %s, %s, %s) RETURNING {}"
            ).format(_REPLY),
            (ticket_id, who.workspace_id, who.user_id, body.body),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("reply insert returned no row")
    return SupportReplyOut(**row)


async def export_tickets(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT id FROM support_tickets WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY created_at, id",
            (who.workspace_id, who.user_id),
        )
        for (ticket_id,) in await cur.fetchall():
            found.append((await _detail(conn, ticket_id)).model_dump(mode="json"))
    return found


async def _detail(conn: AsyncConnection, ticket_id: UUID) -> SupportTicketDetailOut:
    """RLS keeps it to the scope's own person; anyone else's is not found."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} FROM support_tickets WHERE id = %s").format(_TICKET), (ticket_id,)
        )
        ticket = await cur.fetchone()
        if ticket is None:
            raise NotFoundError
        await cur.execute(
            sql.SQL(
                "SELECT {} FROM support_ticket_replies WHERE ticket_id = %s ORDER BY created_at, id"
            ).format(_REPLY),
            (ticket_id,),
        )
        replies = [SupportReplyOut(**row) for row in await cur.fetchall()]
    return SupportTicketDetailOut(**ticket, replies=replies)


async def add_barrier_report(pool: AsyncConnectionPool, body: BarrierReportIn) -> None:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await conn.execute(
            "INSERT INTO barrier_reports (text, page, contact_email) VALUES (%s, %s, %s)",
            (body.text, body.page, body.contact_email),
        )


async def forget_old_contacts(queue_pool: AsyncConnectionPool) -> int:
    """Empties barrier reporters' emails older than 90 days, up to 1000 a call; returns how many."""
    async with queue_pool.connection() as conn:
        cur = await conn.execute("SELECT barrier_contacts_forget()")
        row = await cur.fetchone()
    return int(row[0]) if row else 0

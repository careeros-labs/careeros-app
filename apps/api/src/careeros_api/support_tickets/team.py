"""Contact support, the team's side, for the founders' commands. conn acts as careeros_owner inside
a transaction. Every look writes a 'staff' row to the legal log first, in that same transaction, so
nobody sees a ticket without a record of it. A web console waits for staff sign-in (CO-ADM-04)."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def _log(
    conn: AsyncConnection, action: str, ticket_id: UUID | None, workspace_id: UUID | None
) -> None:
    await conn.execute(
        "INSERT INTO legal.legal_log (actor_kind, action, object_type, object_id, workspace_id,"
        " result) VALUES ('staff', %s, 'support_ticket', %s, %s, 'ok')",
        (action, ticket_id, workspace_id),
    )


async def _find(conn: AsyncConnection, ticket_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, workspace_id, user_id FROM support_tickets WHERE id = %s", (ticket_id,)
        )
        return await cur.fetchone()


async def waiting(conn: AsyncConnection) -> list[dict[str, Any]]:
    """Tickets not solved, longest waiting first: ids, states and times, never the text."""
    await _log(conn, "support.list", None, None)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, state, page, created_at, updated_at FROM support_tickets"
            " WHERE state <> 'solved' ORDER BY updated_at, id"
        )
        return await cur.fetchall()


async def show(conn: AsyncConnection, ticket_id: UUID) -> dict[str, Any] | None:
    """The ticket with its replies, oldest first; None when there is no such ticket."""
    found = await _find(conn, ticket_id)
    if found is None:
        return None
    await _log(conn, "support.read", ticket_id, found["workspace_id"])
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, question, page, record_ids, state, created_at FROM support_tickets"
            " WHERE id = %s",
            (ticket_id,),
        )
        ticket = await cur.fetchone()
        await cur.execute(
            "SELECT from_team, body, created_at FROM support_ticket_replies WHERE ticket_id = %s"
            " ORDER BY created_at, id",
            (ticket_id,),
        )
        replies = await cur.fetchall()
    return {**(ticket or {}), "replies": replies}


async def reply(conn: AsyncConnection, ticket_id: UUID, body: str, solved: bool) -> str | None:
    """Keeps the team's answer and returns the person's email to send it to; None when there is
    no such ticket. The caller sends the email after the transaction ends."""
    found = await _find(conn, ticket_id)
    if found is None:
        return None
    await _log(conn, "support.reply", ticket_id, found["workspace_id"])
    await conn.execute(
        "INSERT INTO support_ticket_replies (ticket_id, workspace_id, user_id, from_team, body)"
        " VALUES (%s, %s, %s, true, %s)",
        (ticket_id, found["workspace_id"], found["user_id"], body),
    )
    await conn.execute(
        "UPDATE support_tickets SET state = %s, updated_at = now() WHERE id = %s",
        ("solved" if solved else "waiting_on_user", ticket_id),
    )
    cur = await conn.execute("SELECT email FROM users WHERE id = %s", (found["user_id"],))
    row = await cur.fetchone()
    return None if row is None else str(row[0])

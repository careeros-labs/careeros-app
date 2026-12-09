"""SQL for automatic replies. Reading, adding and stopping run as careeros_app in one person's
scope; claiming and finishing a send run as the scheduler's role through the database's own
functions (migration 0077), the only way a reply becomes sending or sent."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from careeros_api.mail.repo import Scope

_MAIL = (
    "SELECT m.id AS mail_id, m.provider_id, m.thread_id, m.from_address, m.subject,"
    " m.received_at, m.direction, m.sender_flags, m.application_id"
)
_OUTBOX = (
    ", o.id, o.reply_type, o.body_enc, o.status, o.reason, o.created_at, o.send_after,"
    " o.decided_at, o.sent_at, (SELECT j.title FROM applications a JOIN jobs j ON j.id = a.job_id"
    " WHERE a.workspace_id = m.workspace_id AND a.id = m.application_id) AS job_title"
    " FROM mail_outbox o JOIN mail_messages m ON m.id = o.mail_id"
)


async def mailbox(conn: AsyncConnection, who: Scope, send_scope: str) -> dict[str, Any] | None:
    """The automatic-reply settings of the person's mailbox, whether Google granted
    `send_scope`, and whether mail is being read (not paused, no reconnect needed)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT auto_reply_types AS types, auto_reply_hold_minutes AS hold_minutes,"
            " %s = ANY(scopes) AS send_granted, NOT paused AND NOT needs_reconnect AS reading"
            " FROM mail_accounts WHERE workspace_id = %s AND user_id = %s",
            (send_scope, who.workspace_id, who.user_id),
        )
        return await cur.fetchone()


async def kept_mail(conn: AsyncConnection, who: Scope, mail_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MAIL + " FROM mail_messages m WHERE m.workspace_id = %s AND m.user_id = %s"
            " AND m.id = %s",
            (who.workspace_id, who.user_id, mail_id),
        )
        return await cur.fetchone()


async def wrote_to_before(
    conn: AsyncConnection, who: Scope, address: str, before: datetime
) -> bool:
    """The person sent mail to exactly this address before `before` (a kept sent mail's
    from_address is who it went to)."""
    cur = await conn.execute(
        "SELECT EXISTS (SELECT 1 FROM mail_messages WHERE workspace_id = %s AND user_id = %s"
        " AND direction = 'sent' AND lower(from_address) = lower(%s) AND received_at < %s)",
        (who.workspace_id, who.user_id, address, before),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def taken_today(conn: AsyncConnection, who: Scope) -> int:
    """Replies held, sending or sent that were made in the last 24 hours."""
    cur = await conn.execute(
        "SELECT count(*) FROM mail_outbox WHERE workspace_id = %s AND user_id = %s"
        " AND status IN ('held', 'sending', 'sent') AND created_at > now() - interval '24 hours'",
        (who.workspace_id, who.user_id),
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def add(conn: AsyncConnection, who: Scope, values: dict[str, Any]) -> UUID | None:
    """The new row's id; None when the mail or its thread has a row already."""
    cur = await conn.execute(
        "INSERT INTO mail_outbox (id, workspace_id, user_id, mail_id, thread_id, reply_type,"
        " body_enc, status, reason, send_after, decided_at) VALUES (%(id)s, %(ws)s, %(user)s,"
        " %(mail_id)s, %(thread_id)s, %(reply_type)s, %(body_enc)s, %(status)s, %(reason)s,"
        " now() + make_interval(mins => %(hold_minutes)s),"
        " CASE WHEN %(status)s = 'held' THEN NULL ELSE now() END)"
        " ON CONFLICT DO NOTHING RETURNING id",
        values | {"ws": who.workspace_id, "user": who.user_id},
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def stop(
    conn: AsyncConnection, who: Scope, outbox_id: UUID, status: str, reason: str | None
) -> bool:
    """A held reply becomes undone or refused; False when it was no longer held."""
    cur = await conn.execute(
        "UPDATE mail_outbox SET status = %s, reason = %s, decided_at = now()"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s AND status = 'held' RETURNING id",
        (status, reason, who.workspace_id, who.user_id, outbox_id),
    )
    return await cur.fetchone() is not None


async def stop_for_mail(
    conn: AsyncConnection, who: Scope, mail_id: UUID, status: str, reason: str
) -> UUID | None:
    """The held reply to this mail becomes undone or refused; its id, or None when none was
    held."""
    cur = await conn.execute(
        "UPDATE mail_outbox SET status = %s, reason = %s, decided_at = now()"
        " WHERE workspace_id = %s AND user_id = %s AND mail_id = %s AND status = 'held'"
        " RETURNING id",
        (status, reason, who.workspace_id, who.user_id, mail_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def due(conn: AsyncConnection, who: Scope) -> list[UUID]:
    """Held replies whose Undo window has passed, oldest first."""
    cur = await conn.execute(
        "SELECT id FROM mail_outbox WHERE workspace_id = %s AND user_id = %s AND status = 'held'"
        " AND send_after <= now() ORDER BY send_after, id",
        (who.workspace_id, who.user_id),
    )
    return [row[0] for row in await cur.fetchall()]


async def one(conn: AsyncConnection, who: Scope, outbox_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MAIL + _OUTBOX + " WHERE o.workspace_id = %s AND o.user_id = %s AND o.id = %s",
            (who.workspace_id, who.user_id, outbox_id),
        )
        return await cur.fetchone()


async def page(
    conn: AsyncConnection, who: Scope, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    """Newest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MAIL + _OUTBOX + " WHERE o.workspace_id = %(ws)s AND o.user_id = %(user)s"
            " AND (%(at)s::timestamptz IS NULL OR (o.created_at, o.id) < (%(at)s, %(id)s))"
            " ORDER BY o.created_at DESC, o.id DESC LIMIT %(limit)s",
            {
                "ws": who.workspace_id,
                "user": who.user_id,
                "at": after[0] if after else None,
                "id": after[1] if after else None,
                "limit": limit,
            },
        )
        return await cur.fetchall()


async def claim(queue_conn: AsyncConnection, outbox_id: UUID, cap: int) -> str | None:
    """'sending' when the reply may go now; 'refused' when the person reached `cap` sends in 24
    hours; None when it is no longer held (undone meanwhile)."""
    cur = await queue_conn.execute("SELECT mail_reply_claim(%s, %s)", (outbox_id, cap))
    row = await cur.fetchone()
    return row[0] if row else None


async def finish(
    queue_conn: AsyncConnection, outbox_id: UUID, gmail_message_id: str | None, reason: str | None
) -> None:
    """Sent (Gmail's id) or refused (a reason code)."""
    await queue_conn.execute(
        "SELECT mail_reply_finish(%s, %s, %s)", (outbox_id, gmail_message_id, reason)
    )


async def owners_due(queue_conn: AsyncConnection) -> list[tuple[UUID, UUID]]:
    """(workspace, person) of everyone with a held reply whose time has come."""
    cur = await queue_conn.execute("SELECT workspace_id, user_id FROM mail_replies_due()")
    return [(row[0], row[1]) for row in await cur.fetchall()]

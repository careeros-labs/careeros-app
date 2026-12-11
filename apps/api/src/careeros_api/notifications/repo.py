from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


async def seen_at(conn: AsyncConnection, user_id: UUID) -> datetime | None:
    cur = await conn.execute(
        "SELECT (settings->'notify'->>'seen_at')::timestamptz FROM users WHERE id = %s", (user_id,)
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def mark_seen(conn: AsyncConnection, user_id: UUID) -> None:
    # || keeps every other settings key; notify keeps its other keys too (per-type switches later).
    await conn.execute(
        "UPDATE users SET settings = settings || jsonb_build_object('notify',"
        " coalesce(settings->'notify', '{}') || jsonb_build_object('seen_at', now()))"
        " WHERE id = %s",
        (user_id,),
    )


async def moves_by_others(
    conn: AsyncConnection, workspace_id: UUID, since: datetime, limit: int
) -> list[dict[str, Any]]:
    """Stage moves and replies CareerOS or an agent recorded (never the person's own clicks), on
    applications still in the list."""
    cur = conn.cursor(row_factory=dict_row)
    await cur.execute(
        "SELECT e.id, e.application_id, e.type, e.to_stage, e.at"
        " FROM application_events e JOIN applications a ON a.id = e.application_id"
        " WHERE e.workspace_id = %s AND e.at >= %s AND e.actor <> 'user'"
        " AND a.archived_at IS NULL"
        " AND ((e.type = 'stage_changed' AND e.from_stage IS NOT NULL)"
        " OR e.type = 'reply_received')"
        " ORDER BY e.at DESC LIMIT %s",
        (workspace_id, since, limit),
    )
    return await cur.fetchall()


async def runs(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, since: datetime, limit: int
) -> list[dict[str, Any]]:
    cur = conn.cursor(row_factory=dict_row)
    await cur.execute(
        "SELECT r.id, r.state, r.reason, r.updated_at, j.title FROM autopilot_runs r"
        " JOIN jobs j ON j.id = r.job_id"
        " WHERE r.workspace_id = %s AND r.user_id = %s AND r.updated_at >= %s"
        " AND r.state IN ('needs_you', 'submitted', 'failed')"
        " ORDER BY r.updated_at DESC LIMIT %s",
        (workspace_id, user_id, since, limit),
    )
    return await cur.fetchall()


async def support_replies(
    conn: AsyncConnection, user_id: UUID, since: datetime, limit: int
) -> list[dict[str, Any]]:
    cur = conn.cursor(row_factory=dict_row)
    await cur.execute(
        "SELECT r.id, r.created_at FROM support_ticket_replies r"
        " WHERE r.user_id = %s AND r.from_team AND r.created_at >= %s"
        " ORDER BY r.created_at DESC LIMIT %s",
        (user_id, since, limit),
    )
    return await cur.fetchall()


async def quiet_hours(conn: AsyncConnection, user_id: UUID) -> dict[str, str] | None:
    cur = await conn.execute(
        "SELECT settings->'notify'->'quiet_hours' FROM users WHERE id = %s", (user_id,)
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def set_quiet_hours(
    conn: AsyncConnection, user_id: UUID, window: dict[str, str] | None
) -> None:
    await conn.execute(
        "UPDATE users SET settings = settings || jsonb_build_object('notify',"
        " coalesce(settings->'notify', '{}') || jsonb_build_object('quiet_hours', %s::jsonb))"
        " WHERE id = %s",
        (Jsonb(window), user_id),
    )


async def open_mail_suggestions(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> tuple[int, datetime | None]:
    cur = await conn.execute(
        "SELECT count(*), max(created_at) FROM mail_suggestions"
        " WHERE workspace_id = %s AND user_id = %s AND status = 'proposed'",
        (workspace_id, user_id),
    )
    row = await cur.fetchone()
    return (row[0], row[1]) if row else (0, None)

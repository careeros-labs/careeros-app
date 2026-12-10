"""SQL for follow-ups. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
"""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

# What counts as a reply from the other side: a move into one of these stages, or a "they
# replied" row. One rule for follow-ups, insights and Today; e = an application_events row.
REPLY_STAGES = (
    "screening",
    "assessment",
    "interview",
    "offer",
    "negotiating",
    "accepted",
    "rejected",
)
REPLY_EVENT = "(e.to_stage = ANY(%(reply)s) OR e.type = 'reply_received')"
# A row written by an import of past applications: its time is the moment of the import (or the
# given applied date), never when something really happened, so no clock reads it.
NOT_IMPORTED = "(e.data->>'imported') IS NULL"

# Ported from careeros careeros/applications/events.py: a follow-up sent or a real reply answers
# the reminder only when it came after the current stage began; a snooze counts the same way.
_ACTIVITY = sql.SQL("""
SELECT a.id, a.stage,
  greatest(a.stage_changed_at,
           max(e.at) FILTER (WHERE e.type <> 'follow_up_snoozed' AND {not_imported}),
           (SELECT max(r.starts_at) FROM interview_rounds r
             WHERE r.workspace_id = a.workspace_id AND r.application_id = a.id)
  ) AS last_activity_at,
  max((e.data->>'remind_on')::date)
    FILTER (WHERE e.type = 'follow_up_snoozed' AND e.at >= a.stage_changed_at AND u.id IS NULL)
    AS snoozed_until,
  coalesce(bool_or((e.type = 'follow_up_sent' OR {reply})
                   AND e.at >= a.stage_changed_at), false) AS answered
FROM applications a
LEFT JOIN application_events e ON e.workspace_id = a.workspace_id AND e.application_id = a.id
-- The timeline is append-only, so a reminder an assistant set and the person undid stays there;
-- it just no longer counts.
LEFT JOIN pending_actions u ON u.workspace_id = a.workspace_id AND u.status = 'undone'
  AND u.kind = 'snooze_follow_up' AND u.undo_state->>'event_id' = e.id::text
WHERE a.workspace_id = %(workspace_id)s AND a.user_id = %(user_id)s AND a.stage = ANY(%(stages)s)
  AND a.archived_at IS NULL
GROUP BY a.id
""").format(reply=sql.SQL(REPLY_EVENT), not_imported=sql.SQL(NOT_IMPORTED))


async def activity(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, stages: list[str]
) -> list[dict[str, Any]]:
    """Per application in these stages: its last sign of life, snooze day, and whether answered."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _ACTIVITY,
            {
                "workspace_id": workspace_id,
                "user_id": user_id,
                "stages": stages,
                "reply": list(REPLY_STAGES),
            },
        )
        return await cur.fetchall()


async def waits(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT follow_up_days, ghost_days FROM follow_up_settings"
            " WHERE workspace_id = %s AND user_id = %s",
            (workspace_id, user_id),
        )
        return await cur.fetchone()


async def save_waits(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, values: dict[str, Any]
) -> None:
    await conn.execute(
        "INSERT INTO follow_up_settings (workspace_id, user_id, follow_up_days, ghost_days)"
        " VALUES (%(workspace_id)s, %(user_id)s, %(follow_up_days)s, %(ghost_days)s)"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET"
        " follow_up_days = excluded.follow_up_days, ghost_days = excluded.ghost_days,"
        " updated_at = now()",
        {**values, "workspace_id": workspace_id, "user_id": user_id},
    )

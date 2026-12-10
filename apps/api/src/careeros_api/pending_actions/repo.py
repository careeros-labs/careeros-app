"""SQL for pending actions. Runs as careeros_app; every query names the person as well as the
workspace, and row-level security is the backstop. The target's title comes through the person's
own view of jobs and applications, so a target they cannot see shows no title."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from careeros_api.identity import Principal
from careeros_api.pending_actions.schemas import PendingActionIn

_SELECT = sql.SQL(
    "SELECT p.id, p.kind, p.target_id, p.payload, p.proposed_by, p.reason, p.status,"
    " p.decided_key, p.created_at, p.expires_at, p.decided_at, p.expires_at <= now() AS lapsed,"
    " p.undo_state, p.undone_key, p.decided_at + interval '24 hours' AS undo_until,"
    " coalesce(p.decided_at + interval '24 hours' > now(), false) AS in_undo_window,"
    " j.title, coalesce(c.name, f.facts->'company_as_given'->>'value') AS company_name"
    " FROM pending_actions p"
    " LEFT JOIN applications a ON p.kind <> 'save_job' AND a.id = p.target_id"
    " LEFT JOIN jobs j ON j.id = CASE WHEN p.kind = 'save_job' THEN p.target_id ELSE a.job_id END"
    " LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
    " WHERE p.workspace_id = %s AND p.user_id = %s {where}"
)


async def add(conn: AsyncConnection, who: Principal, asked: PendingActionIn) -> UUID:
    cur = await conn.execute(
        "INSERT INTO pending_actions (workspace_id, user_id, kind, target_id, payload,"
        " proposed_by, reason) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            who.workspace_id,
            who.user_id,
            asked.kind,
            asked.target_id,
            Jsonb(asked.payload),
            asked.proposed_by,
            asked.reason,
        ),
    )
    row = await cur.fetchone()
    if row is None:
        raise RuntimeError("pending action insert returned nothing")
    action_id: UUID = row[0]
    return action_id


async def expire_old(conn: AsyncConnection, who: Principal) -> None:
    await conn.execute(
        "UPDATE pending_actions SET status = 'expired', decided_at = now()"
        " WHERE workspace_id = %s AND user_id = %s AND status = 'pending' AND expires_at <= now()",
        (who.workspace_id, who.user_id),
    )


async def waiting(conn: AsyncConnection, who: Principal, limit: int) -> list[dict[str, Any]]:
    where = sql.SQL("AND p.status = 'pending' ORDER BY p.created_at DESC, p.id DESC LIMIT %s")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_SELECT.format(where=where), (who.workspace_id, who.user_id, limit))
        return await cur.fetchall()


async def lock(conn: AsyncConnection, who: Principal, action_id: UUID) -> dict[str, Any] | None:
    """The row, locked until the transaction ends, so two clicks decide it once."""
    where = sql.SQL("AND p.id = %s FOR UPDATE OF p")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_SELECT.format(where=where), (who.workspace_id, who.user_id, action_id))
        return await cur.fetchone()


async def key_used_elsewhere(
    conn: AsyncConnection, who: Principal, action_id: UUID, key: UUID
) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM pending_actions WHERE workspace_id = %s AND user_id = %s"
        " AND (decided_key = %s OR undone_key = %s) AND id <> %s",
        (who.workspace_id, who.user_id, key, key, action_id),
    )
    return await cur.fetchone() is not None


async def decide(
    conn: AsyncConnection, who: Principal, action_id: UUID, status: str, key: UUID | None
) -> None:
    await conn.execute(
        "UPDATE pending_actions SET status = %s, decided_at = now(), decided_key = %s"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (status, key, who.workspace_id, who.user_id, action_id),
    )


async def changes(conn: AsyncConnection, who: Principal, limit: int) -> list[dict[str, Any]]:
    """Approved (and later undone) ones of the last 7 days, newest first."""
    where = sql.SQL(
        "AND p.status IN ('confirmed', 'undone') AND p.decided_at > now() - interval '7 days'"
        " ORDER BY p.decided_at DESC, p.id DESC LIMIT %s"
    )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_SELECT.format(where=where), (who.workspace_id, who.user_id, limit))
        return await cur.fetchall()


async def remember_undo(
    conn: AsyncConnection, who: Principal, action_id: UUID, state: dict[str, Any]
) -> None:
    await conn.execute(
        "UPDATE pending_actions SET undo_state = %s WHERE workspace_id = %s AND user_id = %s"
        " AND id = %s",
        (Jsonb(state), who.workspace_id, who.user_id, action_id),
    )


async def mark_undone(conn: AsyncConnection, who: Principal, action_id: UUID, key: UUID) -> None:
    await conn.execute(
        "UPDATE pending_actions SET status = 'undone', undone_key = %s"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (key, who.workspace_id, who.user_id, action_id),
    )


async def every(conn: AsyncConnection, who: Principal) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, kind, target_id, payload, proposed_by, reason, status, created_at,"
            " expires_at, decided_at, undo_state FROM pending_actions"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY created_at, id",
            (who.workspace_id, who.user_id),
        )
        return await cur.fetchall()

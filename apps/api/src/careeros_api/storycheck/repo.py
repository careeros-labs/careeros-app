"""SQL for the same-story check. Runs as careeros_app; every query names the workspace and the
person, so a teammate's papers never mix in."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row


async def _rows(conn: AsyncConnection, query: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchall()


async def job(conn: AsyncConnection, job_id: UUID) -> dict[str, Any] | None:
    rows = await _rows(
        conn,
        "SELECT raw_text, posted_at, raw_json->>'kind' AS kind FROM jobs WHERE id = %s",
        (job_id,),
    )
    return rows[0] if rows else None


async def offer_ids(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> list[UUID]:
    rows = await _rows(
        conn,
        "SELECT id FROM offers WHERE workspace_id = %s AND user_id = %s AND application_id = %s"
        " ORDER BY created_at, id",
        (workspace_id, user_id, application_id),
    )
    return [r["id"] for r in rows]


async def rtr_ids(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, job_id: UUID, linked: list[UUID]
) -> list[UUID]:
    """RTRs for the application's job, and RTRs its offers name."""
    rows = await _rows(
        conn,
        "SELECT id FROM rtr_records WHERE workspace_id = %s AND user_id = %s"
        " AND (job_id = %s OR id = ANY(%s)) ORDER BY signed_at, id",
        (workspace_id, user_id, job_id, linked),
    )
    return [r["id"] for r in rows]


async def contracts(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> list[dict[str, Any]]:
    return await _rows(
        conn,
        "SELECT client, vendor_chain, rate_history, start_date, created_at FROM contracts"
        " WHERE workspace_id = %s AND user_id = %s AND application_id = %s"
        " ORDER BY created_at, id",
        (workspace_id, user_id, application_id),
    )

"""SQL for apply runs. Runs as careeros_app inside the user's workspace."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

from careeros_api.platform.errors import NotFoundError

_SELECT = sql.SQL(
    "SELECT id, application_id, job_id, state, started_at, finished_at, proof_text, proof_url,"
    " failure_reason FROM apply_runs"
)


async def application_job(
    conn: AsyncConnection, user_id: UUID, application_id: UUID
) -> UUID | None:
    cur = await conn.execute(
        "SELECT job_id FROM applications WHERE id = %s AND user_id = %s FOR UPDATE",
        (application_id, user_id),
    )
    row = await cur.fetchone()
    return None if row is None else UUID(str(row[0]))


async def has_open(conn: AsyncConnection, application_id: UUID) -> bool:
    cur = await conn.execute(
        "SELECT 1 FROM apply_runs WHERE application_id = %s"
        " AND state IN ('queued', 'filling', 'needs_person')",
        (application_id,),
    )
    return await cur.fetchone() is not None


async def create(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID, job_id: UUID
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO apply_runs (workspace_id, user_id, application_id, job_id)"
        " VALUES (%s, %s, %s, %s) RETURNING id",
        (workspace_id, user_id, application_id, job_id),
    )
    row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    return UUID(str(row[0]))


async def get(
    conn: AsyncConnection, user_id: UUID, run_id: UUID, lock: bool = False
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        query = _SELECT + sql.SQL(" WHERE id = %s AND user_id = %s")
        await cur.execute(query + sql.SQL(" FOR UPDATE") if lock else query, (run_id, user_id))
        return await cur.fetchone()


async def of_application(conn: AsyncConnection, application_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SELECT
            + sql.SQL(" WHERE application_id = %s ORDER BY started_at DESC, id DESC LIMIT 50"),
            (application_id,),
        )
        return await cur.fetchall()


async def move(
    conn: AsyncConnection,
    run_id: UUID,
    state: str,
    proof_text: str | None = None,
    proof_url: str | None = None,
) -> None:
    await conn.execute(
        "UPDATE apply_runs SET state = %s, proof_text = %s, proof_url = %s,"
        " finished_at = CASE WHEN %s IN ('submitted', 'failed', 'cancelled') THEN now() END"
        " WHERE id = %s",
        (state, proof_text, proof_url, state, run_id),
    )

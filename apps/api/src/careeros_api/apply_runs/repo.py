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
    conn: AsyncConnection, user_id: UUID, application_id: UUID, lock: bool = False
) -> UUID | None:
    """The application's job id; lock=True holds the row so two starts cannot race."""
    query = sql.SQL("SELECT job_id FROM applications WHERE id = %s AND user_id = %s")
    cur = await conn.execute(
        query + sql.SQL(" FOR UPDATE") if lock else query, (application_id, user_id)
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


async def already_applied(conn: AsyncConnection, user_id: UUID, job_id: UUID) -> UUID | None:
    """The person's earlier application for this job, or for the same posting under another job
    id (same company, same title), that was applied or has a submitted run. CO-APP-09."""
    cur = await conn.execute(
        "SELECT a.id FROM applications a JOIN jobs j ON j.id = a.job_id"
        " JOIN jobs me ON me.id = %s"
        " LEFT JOIN job_facts jf ON jf.job_id = j.id LEFT JOIN job_facts mf ON mf.job_id = me.id"
        " WHERE a.user_id = %s AND (a.job_id = me.id OR (j.company_id IS NOT NULL"
        " AND j.company_id = me.company_id AND lower(j.title) = lower(me.title)"
        " AND (jf.facts->'location'->'value')"
        " IS NOT DISTINCT FROM (mf.facts->'location'->'value')))"
        " AND (a.stage NOT IN ('saved', 'rejected', 'withdrawn') OR a.applied_at IS NOT NULL"
        " OR EXISTS (SELECT 1 FROM apply_runs r WHERE r.application_id = a.id"
        " AND r.state = 'submitted'))"
        " ORDER BY a.id LIMIT 1",
        (job_id, user_id),
    )
    row = await cur.fetchone()
    return None if row is None else UUID(str(row[0]))


async def lane_of(conn: AsyncConnection, user_id: UUID, application_id: UUID) -> str:
    """The one lane this application sits in (CO-APP-08): vendor_submitted when a vendor sent it,
    auto_prepared when autopilot prepared the job (not skipped), else direct."""
    cur = await conn.execute(
        "SELECT CASE WHEN a.stage = 'submitted_by_vendor' THEN 'vendor_submitted'"
        " WHEN EXISTS (SELECT 1 FROM autopilot_runs r WHERE r.user_id = a.user_id"
        " AND r.job_id = a.job_id AND r.state <> 'skipped') THEN 'auto_prepared'"
        " ELSE 'direct' END FROM applications a WHERE a.id = %s AND a.user_id = %s",
        (application_id, user_id),
    )
    row = await cur.fetchone()
    return "direct" if row is None else str(row[0])


async def review_on(conn: AsyncConnection, user_id: UUID, lane: str) -> bool:
    """The lane's switch; on when the person never saved settings."""
    if lane not in ("direct", "vendor_submitted", "auto_prepared"):
        raise ValueError(lane)
    cur = await conn.execute(
        sql.SQL("SELECT {} FROM autopilot_settings WHERE user_id = %s").format(
            sql.Identifier(f"review_{lane}")
        ),
        (user_id,),
    )
    row = await cur.fetchone()
    return True if row is None else bool(row[0])


async def by_key(
    conn: AsyncConnection, user_id: UUID, column: str, key: UUID
) -> tuple[UUID, UUID, bool] | None:
    """The run that holds this key: (run id, application id, still within 24 hours)."""
    if column not in ("start_key", "submit_key"):
        raise ValueError(column)
    when = "started_at" if column == "start_key" else "finished_at"
    cur = await conn.execute(
        sql.SQL(
            "SELECT id, application_id, {when} > now() - interval '24 hours' FROM apply_runs"
            " WHERE user_id = %s AND {col} = %s"
        ).format(when=sql.Identifier(when), col=sql.Identifier(column)),
        (user_id, key),
    )
    row = await cur.fetchone()
    return None if row is None else (UUID(str(row[0])), UUID(str(row[1])), bool(row[2]))


async def create(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    application_id: UUID,
    job_id: UUID,
    start_key: UUID | None = None,
) -> UUID:
    cur = await conn.execute(
        "INSERT INTO apply_runs (workspace_id, user_id, application_id, job_id, start_key)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (workspace_id, user_id, application_id, job_id, start_key),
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
    submit_key: UUID | None = None,
) -> None:
    await conn.execute(
        "UPDATE apply_runs SET state = %s, proof_text = %s, proof_url = %s, submit_key = %s,"
        " finished_at = CASE WHEN %s IN ('submitted', 'failed', 'cancelled') THEN now() END"
        " WHERE id = %s",
        (state, proof_text, proof_url, submit_key, state, run_id),
    )

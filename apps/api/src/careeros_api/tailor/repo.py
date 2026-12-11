"""SQL for tailoring runs, documents and their changes. Every call runs as careeros_app inside a
scoped transaction, so row-level security keeps each workspace to itself."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from careeros_api import live

_RUN = (
    "SELECT id, kind, state, progress, step, error_code, error_message, document_id,"
    " created_at, updated_at FROM tailor_runs"
)
_DOCUMENT = (
    "SELECT id, user_id, kind, job_id, resume_id, status, version, fact_check, refused_count,"
    " lines_enc, sent_to, sent_at, created_at FROM documents"
)


async def _one(conn: AsyncConnection, query: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, params)
        return await cur.fetchone()


async def runs_and_document_ids_of(
    conn: AsyncConnection, user_id: UUID
) -> tuple[list[dict[str, Any]], list[UUID]]:
    """The person's own runs and document ids; RLS is per workspace, so filter by user too."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_RUN + " WHERE user_id = %s ORDER BY created_at", (user_id,))
        runs = await cur.fetchall()
        await cur.execute(
            "SELECT id FROM documents WHERE user_id = %s ORDER BY created_at", (user_id,)
        )
        return runs, [row["id"] for row in await cur.fetchall()]


async def run_by_key(conn: AsyncConnection, user_id: UUID, key: UUID) -> dict[str, Any] | None:
    return await _one(conn, _RUN + " WHERE user_id = %s AND idempotency_key = %s", (user_id, key))


async def add_run(conn: AsyncConnection, row: dict[str, Any]) -> UUID | None:
    """None when the same key was used at the same moment by another request."""
    cur = await conn.execute(
        "INSERT INTO tailor_runs (workspace_id, user_id, job_id, resume_id, kind, strength,"
        " idempotency_key) VALUES (%(workspace_id)s, %(user_id)s, %(job_id)s, %(resume_id)s,"
        " %(kind)s, %(strength)s, %(key)s) ON CONFLICT DO NOTHING RETURNING id",
        row,
    )
    found = await cur.fetchone()
    return found[0] if found else None


async def get_run(conn: AsyncConnection, run_id: UUID) -> dict[str, Any] | None:
    return await _one(conn, _RUN + " WHERE id = %s", (run_id,))


async def begin_run(conn: AsyncConnection, run_id: UUID, step: str) -> dict[str, Any] | None:
    """Marks a waiting run as running; None when it was started before or is finished."""
    return await _one(
        conn,
        "UPDATE tailor_runs SET state = 'running', progress = 20, step = %s, updated_at = now()"
        " WHERE id = %s AND state = 'queued'"
        " RETURNING workspace_id, user_id, job_id, resume_id, kind, strength",
        (step, run_id),
    )


async def set_progress(conn: AsyncConnection, run_id: UUID, progress: int, step: str) -> None:
    await conn.execute(
        "UPDATE tailor_runs SET progress = %s, step = %s, updated_at = now()"
        " WHERE id = %s AND state = 'running'",
        (progress, step, run_id),
    )


async def end_run(
    conn: AsyncConnection,
    run_id: UUID,
    document_id: UUID | None,
    error: tuple[str, str] | None = None,
) -> bool:
    """Succeeded with a document, or failed with (code, message), and the person's open pages
    hear of it in the same transaction. False if it was not running."""
    code, message = error or (None, None)
    state = "failed" if error else "succeeded"
    cur = await conn.execute(
        "UPDATE tailor_runs SET state = %s, progress = 100, step = NULL, document_id = %s,"
        " error_code = %s, error_message = %s, updated_at = now()"
        " WHERE id = %s AND state IN ('queued', 'running') RETURNING workspace_id, user_id",
        (state, document_id, code, message, run_id),
    )
    row = await cur.fetchone()
    if row is None:
        return False
    await live.publish(conn, row[0], row[1], "task.done", {"task_id": str(run_id), "state": state})
    return True


async def add_document(conn: AsyncConnection, row: dict[str, Any]) -> None:
    await conn.execute(
        "INSERT INTO documents (id, workspace_id, user_id, job_id, resume_id, kind, fact_check,"
        " refused_count, lines_enc, prompt_version) VALUES (%(id)s, %(workspace_id)s,"
        " %(user_id)s, %(job_id)s, %(resume_id)s, %(kind)s, 'passed', %(refused_count)s,"
        " %(lines_enc)s, %(prompt_version)s)",
        row,
    )


async def add_changes(conn: AsyncConnection, rows: list[dict[str, Any]]) -> None:
    async with conn.cursor() as cur:
        await cur.executemany(
            "INSERT INTO document_changes (id, workspace_id, user_id, document_id, position,"
            " line_n, before_enc, after_enc, reason_enc, proof_lines) VALUES (%(id)s,"
            " %(workspace_id)s, %(user_id)s, %(document_id)s, %(position)s, %(line_n)s,"
            " %(before_enc)s, %(after_enc)s, %(reason_enc)s, %(proof_lines)s)",
            rows,
        )


async def get_document(
    conn: AsyncConnection, document_id: UUID, *, lock: bool = False
) -> dict[str, Any] | None:
    query = _DOCUMENT + " WHERE id = %s FOR UPDATE" if lock else _DOCUMENT + " WHERE id = %s"
    return await _one(conn, query, (document_id,))


async def changes_of(conn: AsyncConnection, document_id: UUID) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, line_n, before_enc, after_enc, reason_enc, proof_lines, status"
            " FROM document_changes WHERE document_id = %s ORDER BY position",
            (document_id,),
        )
        return await cur.fetchall()


async def set_change(
    conn: AsyncConnection, document_id: UUID, change_id: UUID, status: str
) -> bool:
    cur = await conn.execute(
        "UPDATE document_changes SET status = %s WHERE id = %s AND document_id = %s",
        (status, change_id, document_id),
    )
    return cur.rowcount == 1


async def set_document(conn: AsyncConnection, document_id: UUID, status: str) -> None:
    await conn.execute(
        "UPDATE documents SET status = %(status)s, version = version + 1,"
        " approved_at = CASE WHEN %(status)s = 'approved' THEN now()"
        " WHEN %(status)s = 'draft' THEN NULL ELSE approved_at END WHERE id = %(id)s",
        {"status": status, "id": document_id},
    )


_VERSION = (
    "SELECT d.id, d.user_id, d.kind, d.job_id, d.resume_id, d.status,"
    " coalesce(d.approved_at, d.created_at)"
    " AS approved_at, j.title AS job_title, c.name AS company, j.raw_text,"
    " coalesce((SELECT array_agg(p.pinned_for ORDER BY p.pinned_for) FROM resume_pins p"
    "   WHERE p.document_id = d.id), '{}') AS pinned_for"
    " FROM documents d JOIN jobs j ON j.id = d.job_id LEFT JOIN companies c ON c.id = j.company_id"
)


async def versions(
    conn: AsyncConnection, user_id: UUID, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    """The person's approved and sent resumes, the newest approval first."""
    page = " AND (coalesce(d.approved_at, d.created_at), d.id) < (%s, %s)" if after else ""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _VERSION + " WHERE d.user_id = %s AND d.kind = 'resume'"
            " AND d.status IN ('approved', 'sent')"
            + page
            + " ORDER BY coalesce(d.approved_at, d.created_at) DESC, d.id DESC LIMIT %s",
            (user_id, *(after or ()), limit),
        )
        return await cur.fetchall()


async def version_for_application(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> UUID | None:
    """The resume the person sent for this application's job, else the newest approved one."""
    cur = await conn.execute(
        "SELECT d.id FROM applications a JOIN documents d ON d.job_id = a.job_id"
        " WHERE a.workspace_id = %s AND a.user_id = %s AND a.id = %s AND d.workspace_id = %s"
        " AND d.user_id = %s AND d.kind = 'resume' AND d.status IN ('approved', 'sent')"
        " ORDER BY d.status = 'sent' DESC, coalesce(d.approved_at, d.created_at) DESC LIMIT 1",
        (workspace_id, user_id, application_id, workspace_id, user_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def version(conn: AsyncConnection, document_id: UUID) -> dict[str, Any] | None:
    return await _one(conn, _VERSION + " WHERE d.id = %s", (document_id,))


async def pin(conn: AsyncConnection, row: dict[str, Any]) -> None:
    """Pinning another version for the same company or end client moves the pin to it."""
    await conn.execute(
        "INSERT INTO resume_pins (workspace_id, user_id, document_id, pinned_for, name_key)"
        " VALUES (%(workspace_id)s, %(user_id)s, %(document_id)s, %(on)s, %(key)s)"
        " ON CONFLICT (workspace_id, user_id, pinned_for, name_key)"
        " DO UPDATE SET document_id = EXCLUDED.document_id, pinned_at = now()",
        row,
    )


async def unpin(conn: AsyncConnection, document_id: UUID, on: str) -> None:
    await conn.execute(
        "DELETE FROM resume_pins WHERE document_id = %s AND pinned_for = %s", (document_id, on)
    )


async def all_pins(conn: AsyncConnection) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT document_id, pinned_for, name_key, pinned_at FROM resume_pins"
            " ORDER BY pinned_at"
        )
        return await cur.fetchall()


async def pins(conn: AsyncConnection, company_key: str, client_key: str) -> list[dict[str, Any]]:
    """The person's pins for these names (row-level security keeps them to the person)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT document_id, pinned_for FROM resume_pins"
            " WHERE (pinned_for = 'company' AND name_key = %s)"
            " OR (pinned_for = 'end_client' AND name_key = %s) ORDER BY pinned_for",
            (company_key, client_key),
        )
        return await cur.fetchall()


async def ai_paused(conn: AsyncConnection, user_id: UUID) -> bool:
    cur = await conn.execute(
        "SELECT coalesce((settings->>'ai_paused')::boolean, false) FROM users WHERE id = %s",
        (user_id,),
    )
    found = await cur.fetchone()
    return bool(found and found[0])


async def set_ai_paused(conn: AsyncConnection, user_id: UUID, paused: bool) -> None:
    await conn.execute(
        "UPDATE users SET settings = settings || jsonb_build_object('ai_paused', %s::boolean)"
        " WHERE id = %s",
        (paused, user_id),
    )


# Runs that ended with one of these never called the AI, so they use no daily or monthly slot.
# A failed run with any other code may have called it (internal also covers a worker that died
# mid-run), so it counts.
NEVER_CALLED_AI = ["ai_paused", "not_configured", "not_started"]


async def runs_since(conn: AsyncConnection, user_id: UUID, since: datetime) -> int:
    """The person's own runs that may have used the AI; RLS is per workspace, so filter by user
    too."""
    cur = await conn.execute(
        "SELECT count(*) FROM tailor_runs WHERE user_id = %s AND created_at >= %s"
        " AND NOT (state = 'failed' AND coalesce(error_code, '') = ANY(%s))",
        (user_id, since, NEVER_CALLED_AI),
    )
    found = await cur.fetchone()
    return found[0] if found else 0


async def mark_resume_sent(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    job_id: UUID,
    document_id: UUID | None,
) -> UUID | None:
    """The person said they submitted: the resume version they sent for this job is marked sent
    (frozen from now on). document_id names it; without one, the one already sent or the newest
    approved one for this job. None when there is no approved version; a named one that is not
    the person's approved or sent resume for this job is None too (the caller refuses it)."""
    cur = await conn.execute(
        "SELECT id FROM documents WHERE workspace_id = %s AND user_id = %s AND job_id = %s"
        " AND kind = 'resume' AND status IN ('approved', 'sent') AND (%s::uuid IS NULL OR id = %s)"
        " ORDER BY status = 'sent' DESC, coalesce(approved_at, created_at) DESC LIMIT 1",
        (workspace_id, user_id, job_id, document_id, document_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    # A version already sent stays exactly as it was (sent_is_frozen); only an approved one moves.
    await conn.execute(
        "UPDATE documents SET status = 'sent', sent_at = now()"
        " WHERE id = %s AND status = 'approved'",
        (row[0],),
    )
    found: UUID = row[0]
    return found

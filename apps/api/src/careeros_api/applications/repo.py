"""SQL for applications. Runs as careeros_app inside the user's workspace.

Every query also filters on workspace_id; row-level security is the backstop, not the only wall.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from careeros_api.applications.schemas import ListFilters

_COLUMNS = sql.SQL(
    "a.id, a.stage, a.stage_changed_at, a.applied_at, a.created_at, a.version,"
    " a.tags, a.archived_at,"
    " j.id AS job_id, j.title AS job_title,"
    # A captured job has no shared company; it shows the name its page gave.
    " coalesce(c.name, f.facts->'company_as_given'->>'value') AS company_name,"
    " f.facts->'workplace'->>'value' AS job_workplace"
)
_FROM = sql.SQL(
    "FROM applications a JOIN jobs j ON j.id = a.job_id"
    " LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
)


async def job_is_visible(conn: AsyncConnection, job_id: UUID) -> bool:
    """The foreign key ignores row-level security, so check the job is one this user may see."""
    cur = await conn.execute("SELECT 1 FROM jobs WHERE id = %s", (job_id,))
    return await cur.fetchone() is not None


# The data of a timeline row written by an import of past applications. Insights and follow-ups
# read no time from it: it is when the import ran, not when anything happened.
IMPORTED = {"imported": True}
# The data key of the timeline rows a mail's Track wrote; they alone may be undone with it.
TRACKED = "tracked_from_mail"


async def lock_own(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> bool:
    """Locks the person's application until the transaction ends, so a note, receipt or mail
    link added at the same moment waits; False when it is not theirs."""
    cur = await conn.execute(
        "SELECT 1 FROM applications WHERE id = %s AND workspace_id = %s AND user_id = %s"
        " FOR UPDATE",
        (application_id, workspace_id, user_id),
    )
    return await cur.fetchone() is not None


async def delete_saved(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    application_id: UUID,
    made_by_mail: UUID | None = None,
) -> bool:
    """Deletes the application only while it is saved and nothing else points at it: no event
    besides its creation (made_by_mail: besides its creation and the moves that mail's Track
    wrote, and only when that Track made it), no interview round, offer, contract, receipt, mail,
    mail suggestion, contact or call link, or referral ask. Several would go with it (ON DELETE
    CASCADE), so they must block it. A new table that points at applications must be added here too.

    These checks run under row-level security, so they see only the person's own rows. That is
    enough while every row pointing at an application is the same person's (person_only on all
    of them); a shared row would need this check run as the owner role."""
    cur = await conn.execute(
        "DELETE FROM applications a WHERE a.id = %(id)s AND a.workspace_id = %(ws)s"
        " AND a.user_id = %(user)s AND a.stage = 'saved'"
        " AND NOT EXISTS (SELECT 1 FROM application_events e WHERE e.application_id = a.id"
        "   AND NOT (e.type = 'stage_changed' AND e.from_stage IS NULL"
        "            AND e.to_stage IS NOT DISTINCT FROM 'saved')"
        "   AND NOT coalesce(e.data->>'tracked_from_mail' = %(mail)s, false))"
        " AND (%(mail)s::text IS NULL OR EXISTS (SELECT 1 FROM application_events t"
        "   WHERE t.application_id = a.id AND t.from_stage IS NULL"
        "   AND t.data->>'tracked_from_mail' = %(mail)s))"
        " AND NOT EXISTS (SELECT 1 FROM interview_rounds r WHERE r.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM contracts c WHERE c.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM application_receipts p WHERE p.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM mail_messages m WHERE m.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM mail_suggestions s WHERE s.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM contact_applications ca WHERE ca.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM call_applications cl WHERE cl.application_id = a.id)"
        " AND NOT EXISTS (SELECT 1 FROM referral_asks ra WHERE ra.application_id = a.id)"
        " RETURNING a.id",
        {
            "id": application_id,
            "ws": workspace_id,
            "user": user_id,
            "mail": str(made_by_mail) if made_by_mail else None,
        },
    )
    return await cur.fetchone() is not None


async def tracked_version(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID, mail_id: UUID
) -> int | None:
    """The version of the application when this mail's Track made it, else None; locked."""
    cur = await conn.execute(
        "SELECT a.version FROM applications a WHERE a.id = %s AND a.workspace_id = %s"
        " AND a.user_id = %s AND EXISTS (SELECT 1 FROM application_events t"
        "  WHERE t.application_id = a.id AND t.from_stage IS NULL AND t.data->>%s = %s)"
        " FOR UPDATE",
        (application_id, workspace_id, user_id, TRACKED, str(mail_id)),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def create(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    job_id: UUID,
    stage: str = "saved",
    applied_at: datetime | None = None,
    imported: bool = False,
    mail_id: UUID | None = None,
) -> tuple[UUID, bool]:
    """Returns (application id, created). One application per job per person. stage,
    applied_at and imported are for applications brought in from the person's own spreadsheet;
    mail_id marks the creation row as made by that mail's Track (so its undo can find it)."""
    cur = await conn.execute(
        "INSERT INTO applications (workspace_id, user_id, job_id, stage, applied_at)"
        " VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (workspace_id, user_id, job_id) DO NOTHING RETURNING id",
        (workspace_id, user_id, job_id, stage, applied_at),
    )
    row = await cur.fetchone()
    if row is not None:
        data = IMPORTED if imported else {TRACKED: str(mail_id)} if mail_id else None
        await _record(conn, workspace_id, row[0], None, stage, data=data)
        return row[0], True
    cur = await conn.execute(
        "SELECT id FROM applications WHERE workspace_id = %s AND job_id = %s",
        (workspace_id, job_id),
    )
    existing = await cur.fetchone()
    if existing is None:
        raise RuntimeError("application vanished between insert and select")
    return existing[0], False


async def get(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} {} WHERE a.workspace_id = %s AND a.id = %s").format(_COLUMNS, _FROM),
            (workspace_id, application_id),
        )
        return await cur.fetchone()


async def owner(conn: AsyncConnection, workspace_id: UUID, application_id: UUID) -> UUID | None:
    """The person whose application it is, or None when this workspace has no such application."""
    cur = await conn.execute(
        "SELECT user_id FROM applications WHERE workspace_id = %s AND id = %s",
        (workspace_id, application_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def get_many(
    conn: AsyncConnection, workspace_id: UUID, application_ids: list[UUID]
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL("SELECT {} {} WHERE a.workspace_id = %s AND a.id = ANY(%s)").format(
                _COLUMNS, _FROM
            ),
            (workspace_id, application_ids),
        )
        return await cur.fetchall()


async def list_page(
    conn: AsyncConnection,
    workspace_id: UUID,
    filters: ListFilters,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[dict[str, Any]]:
    parts: list[sql.Composable] = [
        sql.SQL("a.workspace_id = %s"),
        sql.SQL("a.archived_at IS NOT NULL" if filters.archived else "a.archived_at IS NULL"),
    ]
    params: list[object] = [workspace_id]
    if filters.stages:
        parts.append(sql.SQL("a.stage = ANY(%s)"))
        params.append(list(filters.stages))
    if filters.tag is not None:
        parts.append(sql.SQL("%s = ANY(a.tags)"))
        params.append(filters.tag)
    oldest = filters.sort == "changed_asc"
    if after is not None:
        parts.append(
            sql.SQL("(a.stage_changed_at, a.id) {} (%s, %s)").format(
                sql.SQL(">" if oldest else "<")
            )
        )
        params += [after[0], after[1]]
    order = sql.SQL("ASC" if oldest else "DESC")
    query = sql.SQL(
        "SELECT {} {} WHERE {} ORDER BY a.stage_changed_at {order}, a.id {order} LIMIT %s"
    ).format(_COLUMNS, _FROM, sql.SQL(" AND ").join(parts), order=order)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, [*params, limit])
        return await cur.fetchall()


async def export_rows(conn: AsyncConnection, workspace_id: UUID) -> list[dict[str, Any]]:
    """Every application of the workspace with the job facts the exports need, newest change
    first; the resume is the one sent for the job, else the newest approved (as in tailor)."""
    query = sql.SQL(
        "SELECT {}, j.url AS job_url, j.apply_url AS job_apply_url,"
        " f.facts->'pay'->'value' AS job_pay, f.facts->'tax_terms'->'value' AS job_tax_terms,"
        " coalesce(b.reader, j.source) AS job_source, j.posted_at AS job_posted_at,"
        " f.facts->'employment_type'->'value' AS job_employment,"
        " f.facts->'location'->'value' AS job_location, j.raw_text AS job_text,"
        " r.status AS resume_status, coalesce(r.sent_at, r.approved_at) AS resume_at"
        " {} LEFT JOIN boards b ON b.id = j.board_id"
        " LEFT JOIN LATERAL (SELECT d.status, d.sent_at, d.approved_at FROM documents d"
        "  WHERE d.job_id = a.job_id AND d.workspace_id = a.workspace_id AND d.user_id = a.user_id"
        "  AND d.kind = 'resume' AND d.status IN ('approved', 'sent')"
        "  ORDER BY d.status = 'sent' DESC, coalesce(d.approved_at, d.created_at) DESC LIMIT 1"
        " ) r ON true"
        " WHERE a.workspace_id = %s ORDER BY a.stage_changed_at DESC, a.id DESC"
    ).format(_COLUMNS, _FROM)
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (workspace_id,))
        return await cur.fetchall()


async def change_stage(
    conn: AsyncConnection,
    workspace_id: UUID,
    application_id: UUID,
    version: int,
    stage: str,
    data: dict[str, Any] | None = None,
    actor: str = "user",
) -> str:
    """Returns "changed", "same", "stale" (version is old) or "missing". data: small facts kept
    on the timeline row, such as the mail the move came from."""
    cur = await conn.execute(
        "SELECT stage, version FROM applications WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, application_id),
    )
    row = await cur.fetchone()
    if row is None:
        return "missing"
    current, current_version = row
    if current_version != version:
        return "stale"
    if current == stage:
        return "same"
    await conn.execute(
        "UPDATE applications SET stage = %s, stage_changed_at = now(), version = version + 1,"
        " applied_at = coalesce(applied_at, CASE WHEN %s = 'applied' THEN now() END)"
        " WHERE workspace_id = %s AND id = %s",
        (stage, stage, workspace_id, application_id),
    )
    await _record(conn, workspace_id, application_id, current, stage, actor, data)
    return "changed"


async def lock_marks(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID
) -> tuple[list[str], datetime | None, int] | None:
    """(tags, archived_at, version), locked until the transaction ends; None when not here."""
    cur = await conn.execute(
        "SELECT tags, archived_at, version FROM applications"
        " WHERE workspace_id = %s AND id = %s FOR UPDATE",
        (workspace_id, application_id),
    )
    row = await cur.fetchone()
    return (row[0], row[1], row[2]) if row else None


async def set_marks(
    conn: AsyncConnection,
    workspace_id: UUID,
    application_id: UUID,
    tags: list[str],
    archived_at: datetime | None,
) -> None:
    await conn.execute(
        "UPDATE applications SET tags = %s, archived_at = %s, version = version + 1"
        " WHERE workspace_id = %s AND id = %s",
        (tags, archived_at, workspace_id, application_id),
    )


async def list_views(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, name, settings, updated_at FROM application_views"
            " WHERE workspace_id = %s AND user_id = %s ORDER BY lower(name), id",
            (workspace_id, user_id),
        )
        return await cur.fetchall()


async def save_view(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, name: str, settings: dict[str, Any]
) -> tuple[dict[str, Any], bool]:
    """Returns (the view, created). The same name again replaces its settings."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO application_views (workspace_id, user_id, name, settings)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT (workspace_id, user_id, name)"
            " DO UPDATE SET settings = EXCLUDED.settings, updated_at = now()"
            " RETURNING id, name, settings, updated_at, xmax = 0 AS created",
            (workspace_id, user_id, name, Jsonb(settings)),
        )
        row = await cur.fetchone()
    if row is None:
        raise RuntimeError("view upsert returned no row")
    return row, row.pop("created")


async def delete_view(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, view_id: UUID
) -> bool:
    cur = await conn.execute(
        "DELETE FROM application_views WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (workspace_id, user_id, view_id),
    )
    return cur.rowcount == 1


async def stages_for_jobs(
    conn: AsyncConnection, workspace_id: UUID, job_ids: list[UUID]
) -> dict[UUID, tuple[UUID, str]]:
    """job id → (application id, stage), for the jobs this workspace has saved or applied to."""
    cur = await conn.execute(
        "SELECT job_id, id, stage FROM applications WHERE workspace_id = %s AND job_id = ANY(%s)",
        (workspace_id, job_ids),
    )
    return {row[0]: (row[1], row[2]) for row in await cur.fetchall()}


async def _record(
    conn: AsyncConnection,
    workspace_id: UUID,
    application_id: UUID,
    from_stage: str | None,
    to_stage: str,
    actor: str = "user",
    data: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        "INSERT INTO application_events"
        " (workspace_id, application_id, actor, from_stage, to_stage, data)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (workspace_id, application_id, actor, from_stage, to_stage, Jsonb(data) if data else None),
    )


_EVENT = sql.SQL("id, type, at, actor, from_stage, to_stage, note_enc, data")


async def add_event(conn: AsyncConnection, values: dict[str, Any]) -> dict[str, Any] | None:
    """Adds one timeline row; None when its Idempotency-Key was used before. The log is
    append-only: the app can never change or delete a row."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "INSERT INTO application_events"
                " (id, workspace_id, application_id, actor, type, note_enc, data, idempotency_key)"
                " VALUES (%(id)s, %(workspace_id)s, %(application_id)s, 'user', %(type)s,"
                " %(note_enc)s, %(data)s, %(idempotency_key)s)"
                " ON CONFLICT (workspace_id, idempotency_key) WHERE idempotency_key IS NOT NULL"
                " DO NOTHING RETURNING {}"
            ).format(_EVENT),
            {**values, "data": Jsonb(values["data"]) if values["data"] else None},
        )
        return await cur.fetchone()


async def event_by_key(
    conn: AsyncConnection, workspace_id: UUID, key: UUID
) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            sql.SQL(
                "SELECT {}, application_id FROM application_events"
                " WHERE workspace_id = %s AND idempotency_key = %s"
            ).format(_EVENT),
            (workspace_id, key),
        )
        return await cur.fetchone()


async def timeline(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID
) -> list[dict[str, Any]]:
    """With the sender and date of the mail a move by mail came from, while that mail is kept
    (the sender is read from the mail, never copied into the append-only log)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT e.id, e.type, e.at, e.actor, e.from_stage, e.to_stage, e.note_enc, e.data,"
            " m.from_address AS mail_from, m.received_at AS mail_at FROM application_events e"
            " LEFT JOIN mail_messages m ON e.actor = 'system' AND m.workspace_id = e.workspace_id"
            " AND m.id = (e.data->>'mail_id')::uuid"
            " WHERE e.workspace_id = %s AND e.application_id = %s ORDER BY e.at DESC, e.id DESC",
            (workspace_id, application_id),
        )
        return await cur.fetchall()

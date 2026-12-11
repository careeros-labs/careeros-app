"""SQL for autopilot. Runs as careeros_app inside the user's workspace; every query also filters
on the workspace and the person."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

_SETTINGS = (
    "mode",
    "daily_cap",
    "company_cap",
    "max_age_days",
    "min_fit",
    "tax_terms",
    "pause_until",
)
_RUN = sql.SQL(
    "SELECT r.id, r.state, r.reason, r.skipped_from, r.reason_before_skip, r.version,"
    " r.created_at, r.updated_at,"
    " r.job_id,"
    " j.title AS job_title, j.apply_url AS job_apply_url,"
    # A captured job has no shared company; it shows the name its page gave.
    " coalesce(c.name, f.facts->'company_as_given'->>'value') AS company_name"
    " FROM autopilot_runs r JOIN jobs j ON j.id = r.job_id"
    " LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
    " WHERE r.workspace_id = %s AND r.user_id = %s"
)


async def settings(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, *, lock: bool = False
) -> dict[str, Any] | None:
    """lock: hold the row until the transaction ends, so two Prepares run one after another."""
    query = sql.SQL(
        "SELECT {} FROM autopilot_settings WHERE workspace_id = %s AND user_id = %s{}"
    ).format(
        sql.SQL(", ").join(map(sql.Identifier, _SETTINGS)),
        sql.SQL(" FOR UPDATE" if lock else ""),
    )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (workspace_id, user_id))
        return await cur.fetchone()


async def save_settings(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, values: dict[str, Any]
) -> None:
    names = [sql.Identifier(name) for name in _SETTINGS]
    query = sql.SQL(
        "INSERT INTO autopilot_settings (workspace_id, user_id, {cols})"
        " VALUES (%(workspace_id)s, %(user_id)s, {vals})"
        " ON CONFLICT (workspace_id, user_id) DO UPDATE SET ({cols}, updated_at) ="
        " ({excluded}, now())"
    ).format(
        cols=sql.SQL(", ").join(names),
        vals=sql.SQL(", ").join(sql.Placeholder(name) for name in _SETTINGS),
        excluded=sql.SQL(", ").join(sql.SQL("EXCLUDED.{}").format(n) for n in names),
    )
    await conn.execute(query, {**values, "workspace_id": workspace_id, "user_id": user_id})


async def runs_made_with(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, key: UUID
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _RUN + sql.SQL(" AND r.prepare_key = %s ORDER BY r.id"), (workspace_id, user_id, key)
        )
        return await cur.fetchall()


async def run_history(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, since: datetime
) -> list[dict[str, Any]]:
    """Every job the person ever had a run for, and whether that run counts toward today's caps
    (made since `since`, not skipped or failed), with its company for the per-company cap."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT r.job_id, (r.created_at > %s AND r.state NOT IN ('skipped', 'failed'))"
            " AS counts, coalesce(j.company_id::text,"
            " lower(trim(f.facts->'company_as_given'->>'value'))) AS company"
            " FROM autopilot_runs r JOIN jobs j ON j.id = r.job_id"
            " LEFT JOIN job_facts f ON f.job_id = j.id"
            " WHERE r.workspace_id = %s AND r.user_id = %s",
            (since, workspace_id, user_id),
        )
        return await cur.fetchall()


async def counted_since(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, since: datetime
) -> int:
    """Runs made since `since` that were not skipped or failed (the usage limit's count)."""
    cur = await conn.execute(
        "SELECT count(*) FROM autopilot_runs WHERE workspace_id = %s AND user_id = %s"
        " AND created_at > %s AND state NOT IN ('skipped', 'failed')",
        (workspace_id, user_id, since),
    )
    row = await cur.fetchone()
    return row[0] if row else 0


async def next_interview(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, start: datetime, end: datetime
) -> datetime | None:
    cur = await conn.execute(
        "SELECT min(starts_at) FROM interview_rounds WHERE workspace_id = %s AND user_id = %s"
        " AND starts_at BETWEEN %s AND %s",
        (workspace_id, user_id, start, end),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def add_run(conn: AsyncConnection, values: dict[str, Any]) -> UUID | None:
    """The new run's id; None when the job already has a run (that one is left as it is)."""
    cur = await conn.execute(
        "INSERT INTO autopilot_runs (workspace_id, user_id, job_id, state, reason, reason_code,"
        " prepare_key) VALUES (%(workspace_id)s, %(user_id)s, %(job_id)s, %(state)s, %(reason)s,"
        " %(code)s, %(key)s)"
        " ON CONFLICT (workspace_id, user_id, job_id) DO NOTHING RETURNING id",
        values,
    )
    row = await cur.fetchone()
    made: UUID | None = row[0] if row else None
    return made


async def run(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, run_id: UUID, *, lock: bool = False
) -> dict[str, Any] | None:
    query = _RUN + sql.SQL(" AND r.id = %s" + (" FOR UPDATE OF r" if lock else ""))
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (workspace_id, user_id, run_id))
        return await cur.fetchone()


async def list_runs(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    state: str | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[dict[str, Any]]:
    """Newest first."""
    query: sql.Composable = _RUN
    params: list[object] = [workspace_id, user_id]
    if state is not None:
        query += sql.SQL(" AND r.state = %s")
        params.append(state)
    if after is not None:
        query += sql.SQL(" AND (r.created_at, r.id) < (%s, %s)")
        params += [after[0], after[1]]
    query += sql.SQL(" ORDER BY r.created_at DESC, r.id DESC LIMIT %s")
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, [*params, limit])
        return await cur.fetchall()


async def counts(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> dict[str, int]:
    cur = await conn.execute(
        "SELECT state, count(*) FROM autopilot_runs WHERE workspace_id = %s AND user_id = %s"
        " GROUP BY state",
        (workspace_id, user_id),
    )
    return {state: int(n) for state, n in await cur.fetchall()}


async def set_state(
    conn: AsyncConnection,
    workspace_id: UUID,
    run_id: UUID,
    state: str,
    reason: str,
    skipped: tuple[str, str] | None = None,
) -> None:
    """skipped: the state and reason a person's skip left, so Undo can put them back."""
    skipped_from, reason_before = skipped or (None, None)
    await conn.execute(
        "UPDATE autopilot_runs SET state = %s, reason = %s, skipped_from = %s,"
        " reason_before_skip = %s, version = version + 1, updated_at = now()"
        " WHERE workspace_id = %s AND id = %s",
        (state, reason, skipped_from, reason_before, workspace_id, run_id),
    )


async def metric_runs(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, since: datetime
) -> list[dict[str, Any]]:
    """The person's runs since a time: day, source, state, code, and whether a submitted one has a
    confirmation mail or a pasted confirmation on its application."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            # The board's reader (lever, greenhouse, careers_site…), else the job's own source.
            "SELECT (r.created_at AT TIME ZONE 'UTC')::date AS day,"
            " coalesce(b.reader, j.source) AS source, r.state,"
            " r.reason_code, r.state = 'submitted' AND EXISTS ("
            "  SELECT 1 FROM applications a WHERE a.workspace_id = r.workspace_id"
            "  AND a.user_id = r.user_id AND a.job_id = r.job_id AND ("
            # The person's own mail and receipts only: a teammate's mail may point at this
            # application (the link checks the workspace, not the person).
            "   EXISTS (SELECT 1 FROM mail_messages m WHERE m.application_id = a.id"
            "           AND m.user_id = r.user_id AND m.category = 'confirmation')"
            "   OR EXISTS (SELECT 1 FROM application_receipts c WHERE c.application_id = a.id"
            "              AND c.user_id = r.user_id AND c.kind = 'confirmation_text')))"
            " AS confirmed"
            " FROM autopilot_runs r JOIN jobs j ON j.id = r.job_id"
            " LEFT JOIN boards b ON b.id = j.board_id"
            " WHERE r.workspace_id = %s AND r.user_id = %s AND r.created_at >= %s",
            (workspace_id, user_id, since),
        )
        return await cur.fetchall()


async def newest_resume(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID
) -> dict[str, Any] | None:
    """The person's own newest upload: id and file name only."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, filename FROM resumes WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY created_at DESC, id DESC LIMIT 1",
            (workspace_id, user_id),
        )
        return await cur.fetchone()


async def evidence_runs(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, answer_keys: list[str]
) -> list[dict[str, Any]]:
    """The person's runs: state, when prepared, when last changed (the submit time for a submitted
    run), when one of its review answers was last saved between the two (edited_at), and when its
    skip was undone (or null)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT *, edited_at IS NOT NULL AS edited FROM (SELECT r.id, r.state, r.created_at,"
            " r.updated_at,"
            " (SELECT max(f.created_at) FROM profile_facts f JOIN profiles p ON p.id = f.profile_id"
            "  WHERE p.user_id = r.user_id AND p.workspace_id = r.workspace_id"
            "  AND f.key = ANY(%(keys)s) AND f.created_at > r.created_at"
            "  AND f.created_at <= r.updated_at) AS edited_at,"
            " (SELECT max(e.occurred_at) FROM action_events e WHERE e.user_id = r.user_id"
            "  AND e.workspace_id = r.workspace_id AND e.type = 'autopilot.undo_skip'"
            "  AND e.data->>'run_id' = r.id::text) AS undone_at"
            " FROM autopilot_runs r WHERE r.workspace_id = %(ws)s AND r.user_id = %(user)s) runs",
            {"keys": answer_keys, "ws": workspace_id, "user": user_id},
        )
        return await cur.fetchall()


async def levels(conn: AsyncConnection, user_id: UUID) -> dict[str, tuple[Any, ...]]:
    """task -> (level, dropped_at, dropped_reason, updated_at)."""
    cur = await conn.execute(
        "SELECT task, level, dropped_at, dropped_reason, updated_at FROM autonomy_levels"
        " WHERE user_id = %s",
        (user_id,),
    )
    return {row[0]: row[1:] for row in await cur.fetchall()}


async def drop_level(
    conn: AsyncConnection,
    workspace_id: UUID,
    user_id: UUID,
    task: str,
    was: int,
    prev_drop: datetime | None,
    now: datetime,
    reason: str,
) -> None:
    """Lower the level by one, but only if the row is still as the caller read it: a second
    reader with the same events changes nothing."""
    await conn.execute(
        "INSERT INTO autonomy_levels (workspace_id, user_id, task, level, dropped_at,"
        " dropped_reason) VALUES (%(ws)s, %(user)s, %(task)s, %(new)s, %(now)s, %(why)s)"
        " ON CONFLICT (user_id, task) DO UPDATE SET level = EXCLUDED.level,"
        " dropped_at = EXCLUDED.dropped_at, dropped_reason = EXCLUDED.dropped_reason,"
        " updated_at = now() WHERE autonomy_levels.level = %(was)s"
        " AND autonomy_levels.dropped_at IS NOT DISTINCT FROM %(prev)s",
        {
            "ws": workspace_id,
            "user": user_id,
            "task": task,
            "new": was - 1,
            "now": now,
            "why": reason,
            "was": was,
            "prev": prev_drop,
        },
    )


async def save_level(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, task: str, level: int
) -> None:
    await conn.execute(
        "INSERT INTO autonomy_levels (workspace_id, user_id, task, level)"
        " VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (user_id, task) DO UPDATE SET level = EXCLUDED.level, updated_at = now(),"
        " dropped_reason = NULL",
        (workspace_id, user_id, task, level),
    )


async def job_sources(conn: AsyncConnection, job_ids: list[UUID]) -> dict[UUID, str]:
    """Each job's ATS: its board's reader (lever, greenhouse…), else the job's own source."""
    cur = await conn.execute(
        "SELECT j.id, coalesce(b.reader, j.source) FROM jobs j"
        " LEFT JOIN boards b ON b.id = j.board_id WHERE j.id = ANY(%s)",
        (job_ids,),
    )
    return {job: source for job, source in await cur.fetchall()}

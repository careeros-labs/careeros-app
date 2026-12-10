"""SQL for vendor records. Runs as careeros_app; every query names the workspace."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, sql
from psycopg.rows import dict_row

from careeros_api.followups.repo import NOT_IMPORTED, REPLY_EVENT, REPLY_STAGES

INTERVIEW_STAGES = ("interview", "offer", "negotiating", "accepted")

# The person's own mail by sender domain: the newest mail, and the distinct jobs vendor
# requirement mails carried in the last 30 days. Matched to vendors by name in Python, as trust is.
_MAIL_BY_DOMAIN = (
    "SELECT d, max(last_at) AS last_at, sum(jobs)::int AS jobs_30d FROM ("
    " SELECT lower(substring(from_address FROM '@([A-Za-z0-9.-]+)[^@]*$')) AS d,"
    " max(received_at) AS last_at, 0 AS jobs FROM mail_messages WHERE workspace_id = %(ws)s"
    " GROUP BY 1"
    " UNION ALL SELECT lower(substring(sender_email FROM '@([A-Za-z0-9.-]+)[^@]*$')),"
    " max(arrived_at), count(DISTINCT job_id) FILTER (WHERE kind = 'vendor_requirement'"
    " AND arrived_at > now() - interval '30 days')"
    " FROM mail_job_sources WHERE workspace_id = %(ws)s AND sender_email IS NOT NULL GROUP BY 1"
    ") m WHERE d IS NOT NULL GROUP BY d"
)

# Per vendor and submission: hours from applying to the first answer, by the follow-up reply
# rule (a "no" is an answer too). Imported rows carry the import time, so no clock reads them.
_REPLY_HOURS = sql.SQL(
    "SELECT r.vendor_key, extract(epoch FROM min(e.at) - a.applied_at) / 3600 AS hours"
    " FROM rtr_records r"
    " JOIN applications a ON a.workspace_id = r.workspace_id AND a.job_id = r.job_id"
    " JOIN application_events e ON e.workspace_id = a.workspace_id AND e.application_id = a.id"
    " AND {reply} AND {not_imported} AND e.at >= a.applied_at"
    " WHERE r.workspace_id = %(ws)s AND r.vendor_key = ANY(%(keys)s) AND a.applied_at IS NOT NULL"
    " GROUP BY r.vendor_key, a.id, a.applied_at"
).format(reply=sql.SQL(REPLY_EVENT), not_imported=sql.SQL(NOT_IMPORTED))


async def mail_by_domain(conn: AsyncConnection, workspace_id: UUID) -> list[tuple[Any, ...]]:
    cur = await conn.execute(_MAIL_BY_DOMAIN, {"ws": workspace_id})
    return await cur.fetchall()


async def reply_hours(
    conn: AsyncConnection, workspace_id: UUID, keys: list[str]
) -> list[tuple[str, float]]:
    params = {"ws": workspace_id, "keys": keys, "reply": list(REPLY_STAGES)}
    cur = await conn.execute(_REPLY_HOURS, params)
    return [(key, float(hours)) for key, hours in await cur.fetchall()]


# One row per vendor with its scorecard, counted from the same workspace's RTRs. A submission is
# an RTR whose job the user also has an application for (one per job); it got a reply by the same
# rule as follow-ups and insights: a reply stage, or a "they replied" row.
_SELECT = sql.SQL(
    "SELECT v.id, v.name, v.kind, v.notes, v.avoid, v.avoid_reason, v.created_at, v.vendor_key,"
    " count(r.id) AS rtrs,"
    " count(r.id) FILTER (WHERE r.withdrawn_at IS NULL AND r.expires_on >= current_date)"
    " AS active_rtrs,"
    " min(r.signed_at) AS first_rtr_at, max(r.signed_at) AS last_rtr_at,"
    " min(r.rate_per_hour) AS min_rate_per_hour, max(r.rate_per_hour) AS max_rate_per_hour,"
    " coalesce((SELECT array_agg(c.end_client ORDER BY c.last DESC) FROM ("
    "   SELECT (array_agg(x.end_client ORDER BY x.signed_at DESC))[1] AS end_client,"
    "   max(x.signed_at) AS last FROM rtr_records x"
    "   WHERE x.workspace_id = v.workspace_id AND x.vendor_key = v.vendor_key"
    "   AND x.end_client IS NOT NULL GROUP BY x.end_client_key ORDER BY last DESC LIMIT 10) c),"
    " '{{}}') AS end_clients,"
    " count(DISTINCT a.id) AS submissions,"
    " count(DISTINCT a.id) FILTER (WHERE a.stage = ANY(%(reply)s) OR EXISTS ("
    "   SELECT 1 FROM application_events e WHERE e.workspace_id = a.workspace_id"
    "   AND e.application_id = a.id AND (e.to_stage = ANY(%(reply)s) OR e.type = 'reply_received')"
    " )) AS replies,"
    # A submission reached an interview: a stage from interview on, or a round was booked.
    " count(DISTINCT a.id) FILTER (WHERE a.stage = ANY(%(interview)s) OR EXISTS ("
    "   SELECT 1 FROM application_events e WHERE e.workspace_id = a.workspace_id"
    "   AND e.application_id = a.id AND e.to_stage = ANY(%(interview)s)"
    " ) OR EXISTS (SELECT 1 FROM interview_rounds ir WHERE ir.application_id = a.id)"
    " ) AS interviews"
    " FROM vendor_records v LEFT JOIN rtr_records r"
    " ON r.workspace_id = v.workspace_id AND r.vendor_key = v.vendor_key"
    " LEFT JOIN applications a ON a.workspace_id = r.workspace_id AND a.job_id = r.job_id"
    " WHERE v.workspace_id = %(ws)s AND {} GROUP BY v.id"
    " ORDER BY max(r.signed_at) DESC NULLS LAST, v.name, v.id LIMIT %(limit)s"
)


async def ensure(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, row: dict[str, Any]
) -> tuple[UUID, bool]:
    """(id, created). A name already on file keeps its record and notes."""
    cur = await conn.execute(
        "INSERT INTO vendor_records (workspace_id, user_id, name, vendor_key, kind, notes, avoid,"
        " avoid_reason) VALUES (%(ws)s, %(user)s, %(name)s, %(vendor_key)s, %(kind)s, %(notes)s,"
        " %(avoid)s, %(avoid_reason)s) ON CONFLICT (workspace_id, user_id, vendor_key) DO NOTHING"
        " RETURNING id",
        {"kind": None, "notes": None, "avoid": False, "avoid_reason": None}
        | row
        | {"ws": workspace_id, "user": user_id},
    )
    made = await cur.fetchone()
    if made is not None:
        return made[0], True
    cur = await conn.execute(
        "SELECT id FROM vendor_records WHERE workspace_id = %s AND vendor_key = %s",
        (workspace_id, row["vendor_key"]),
    )
    found = await cur.fetchone()
    if found is None:
        raise RuntimeError("vendor record vanished between insert and select")
    return found[0], False


async def select(
    conn: AsyncConnection,
    workspace_id: UUID,
    *,
    vendor_id: UUID | None = None,
    vendor_key: str | None = None,
    avoid: bool | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses: list[sql.Composable] = [sql.SQL("true")]
    params: dict[str, Any] = {
        "ws": workspace_id,
        "limit": limit,
        "reply": list(REPLY_STAGES),
        "interview": list(INTERVIEW_STAGES),
    }
    if vendor_id is not None:
        clauses.append(sql.SQL("v.id = %(vendor_id)s"))
        params["vendor_id"] = vendor_id
    if vendor_key is not None:
        clauses.append(sql.SQL("v.vendor_key = %(vendor_key)s"))
        params["vendor_key"] = vendor_key
    if avoid is not None:
        clauses.append(sql.SQL("v.avoid = %(avoid)s"))
        params["avoid"] = avoid
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_SELECT.format(sql.SQL(" AND ").join(clauses)), params)
        return await cur.fetchall()


async def vendor_key(conn: AsyncConnection, workspace_id: UUID, vendor_id: UUID) -> str | None:
    cur = await conn.execute(
        "SELECT vendor_key FROM vendor_records WHERE workspace_id = %s AND id = %s",
        (workspace_id, vendor_id),
    )
    row = await cur.fetchone()
    return str(row[0]) if row else None


async def avoided(
    conn: AsyncConnection, workspace_id: UUID, vendor_key: str
) -> tuple[bool, str | None]:
    """(avoid, reason) for this vendor name; (False, None) when it has no record."""
    cur = await conn.execute(
        "SELECT avoid, avoid_reason FROM vendor_records"
        " WHERE workspace_id = %s AND vendor_key = %s",
        (workspace_id, vendor_key),
    )
    row = await cur.fetchone()
    return (bool(row[0]), row[1] if row[0] else None) if row else (False, None)


async def update(
    conn: AsyncConnection, workspace_id: UUID, vendor_id: UUID, values: dict[str, Any]
) -> bool:
    """values holds only the columns the user sent."""
    sets = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(column)) for column in values
    )
    cur = await conn.execute(
        sql.SQL("UPDATE vendor_records SET {} WHERE workspace_id = %s AND id = %s").format(sets),
        (*values.values(), workspace_id, vendor_id),
    )
    return cur.rowcount == 1

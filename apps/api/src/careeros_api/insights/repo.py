"""SQL for insights: read only. Runs as careeros_app inside the user's workspace, and every query
also filters on workspace_id."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from careeros_api.followups import NOT_IMPORTED, REPLY_EVENT, REPLY_STAGES

# Someone answered: a reply stage (a rejection is an answer too) or a logged "they replied". One
# rule with follow-ups, so both say the same thing.
REPLY = list(REPLY_STAGES)
INTERVIEW = ["interview", "offer", "negotiating", "accepted"]
OFFER = ["offer", "negotiating", "accepted"]
# A positive answer: someone moved you forward (a rejection is a reply, not a positive one). An
# assessment is positive; a screening call is the first live step, so SCREEN leaves assessment out.
POSITIVE = ["screening", "assessment", *INTERVIEW]
SCREEN = ["screening", *INTERVIEW]
NOT_SENT = ["saved", "withdrawn"]

# sent: when it was applied for. A job moved straight from Saved to a later stage was sent by
# then, even though applied_at stays empty. Imported rows give no times (only a given applied
# date does), but still say which stages were reached (replied, interviewed, offered).
_QUERY = """
SELECT a.job_id, a.stage, a.created_at, t.sent, t.first_reply_at, t.interview_at, t.offer_at,
  t.replied, t.interviewed, t.offered, t.positive, t.screened, j.source, j.title,
  rs.resume_id, rs.resume, rs.resume_on,
  rv.vendor, rv.vendor_key,
  f.facts->'tax_terms'->'value' AS tax_terms, f.facts->'poster_kind'->>'value' AS poster_kind
FROM applications a
JOIN LATERAL (
  SELECT least(a.applied_at, min(e.at) FILTER (
      WHERE e.to_stage <> ALL(%(not_sent)s) AND {not_imported})) AS sent,
    min(e.at) FILTER (WHERE {reply_event} AND {not_imported}) AS first_reply_at,
    min(e.at) FILTER (WHERE e.to_stage = ANY(%(interview)s) AND {not_imported}) AS interview_at,
    min(e.at) FILTER (WHERE e.to_stage = ANY(%(offer)s) AND {not_imported}) AS offer_at,
    coalesce(bool_or({reply_event}), false) AS replied,
    coalesce(bool_or(e.to_stage = ANY(%(interview)s)), false) AS interviewed,
    coalesce(bool_or(e.to_stage = ANY(%(offer)s)), false) AS offered,
    coalesce(bool_or(e.to_stage = ANY(%(positive)s)), false) AS positive,
    coalesce(bool_or(e.to_stage = ANY(%(screen)s)), false) AS screened
  FROM application_events e
  WHERE e.workspace_id = a.workspace_id AND e.application_id = a.id
) t ON true
JOIN jobs j ON j.id = a.job_id
LEFT JOIN LATERAL (
  SELECT r.vendor, r.vendor_key FROM rtr_records r
  WHERE r.workspace_id = a.workspace_id AND r.user_id = a.user_id AND r.job_id = a.job_id
    AND r.withdrawn_at IS NULL ORDER BY r.signed_at, r.id LIMIT 1
) rv ON true
LEFT JOIN LATERAL (
  SELECT r.id AS resume_id, r.filename AS resume, r.created_at::date AS resume_on
  FROM documents d JOIN resumes r ON r.id = d.resume_id
  WHERE d.workspace_id = a.workspace_id AND d.user_id = a.user_id AND d.job_id = a.job_id
    AND d.kind = 'resume' AND d.status IN ('approved', 'sent')
  ORDER BY d.status = 'sent' DESC, coalesce(d.approved_at, d.created_at) DESC LIMIT 1
) rs ON true
LEFT JOIN job_facts f ON f.job_id = j.id
WHERE a.workspace_id = %(ws)s AND (a.created_at >= %(since)s OR t.sent >= %(since)s)
""".replace("{reply_event}", REPLY_EVENT).replace("{not_imported}", NOT_IMPORTED)


async def applications(
    conn: AsyncConnection, workspace_id: UUID, since: datetime
) -> list[dict[str, Any]]:
    """Applications saved or sent since `since`, with when each was sent and first reached a
    reply, an interview and an offer (null = not yet, or not known), and whether it did."""
    params = {
        "ws": workspace_id,
        "since": since,
        "not_sent": NOT_SENT,
        "reply": REPLY,
        "interview": INTERVIEW,
        "offer": OFFER,
        "positive": POSITIVE,
        "screen": SCREEN,
    }
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_QUERY, params)
        return await cur.fetchall()


_LAST_INTERVIEW = (
    "SELECT max(e.at) FROM application_events e WHERE e.workspace_id = %s"
    " AND e.to_stage = ANY(%s) AND {not_imported}"
).replace("{not_imported}", NOT_IMPORTED)


async def last_interview(conn: AsyncConnection, workspace_id: UUID) -> datetime | None:
    """When the newest real (not imported) move into the interview stage happened, on any
    application. A later move to offer is not an interview."""
    cur = await conn.execute(_LAST_INTERVIEW, (workspace_id, ["interview"]))
    row = await cur.fetchone()
    return row[0] if row else None


# Each job shown to the person since `since`, once, at its best place in any list, and whether
# they saved or applied to it after it was first shown. A job never shown is not here: no label.
_SHOWN = """
WITH shown AS (
  SELECT job_id, min((data->>'position')::int) AS position, min(occurred_at) AS first_at
  FROM action_events
  WHERE workspace_id = %(ws)s AND user_id = %(user)s AND type = 'job.impression'
    AND occurred_at > %(since)s AND job_id IS NOT NULL
  GROUP BY job_id
)
SELECT s.position, EXISTS (
  SELECT 1 FROM action_events a
  WHERE a.workspace_id = %(ws)s AND a.user_id = %(user)s AND a.job_id = s.job_id
    AND a.type IN ('job.save', 'app.applied') AND a.occurred_at >= s.first_at
) AS liked
FROM shown s
WHERE s.position <= %(top)s
"""


async def shown_jobs(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, since: datetime, top: int
) -> list[tuple[int, bool]]:
    cur = await conn.execute(
        _SHOWN, {"ws": workspace_id, "user": user_id, "since": since, "top": top}
    )
    return [(position, liked) for position, liked in await cur.fetchall()]

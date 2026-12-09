"""SQL for insights: read only. Runs as careeros_app inside the user's workspace, and every query
also filters on workspace_id."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from careeros_api.followups import REPLY_EVENT, REPLY_STAGES

# Someone answered: a reply stage (a rejection is an answer too) or a logged "they replied". One
# rule with follow-ups, so both say the same thing.
REPLY = list(REPLY_STAGES)
INTERVIEW = ["interview", "offer", "negotiating", "accepted"]
OFFER = ["offer", "negotiating", "accepted"]
NOT_SENT = ["saved", "withdrawn"]

# sent: when it was applied for. A job moved straight from Saved to a later stage was sent by
# then, even though applied_at stays empty.
_QUERY = """
SELECT a.job_id, a.stage, a.created_at, t.sent, t.first_reply_at, t.interview_at, t.offer_at,
  j.source,
  f.facts->'tax_terms'->'value' AS tax_terms, f.facts->'poster_kind'->>'value' AS poster_kind
FROM applications a
JOIN LATERAL (
  SELECT least(a.applied_at, min(e.at) FILTER (WHERE e.to_stage <> ALL(%(not_sent)s))) AS sent,
    min(e.at) FILTER (WHERE {reply_event}) AS first_reply_at,
    min(e.at) FILTER (WHERE e.to_stage = ANY(%(interview)s)) AS interview_at,
    min(e.at) FILTER (WHERE e.to_stage = ANY(%(offer)s)) AS offer_at
  FROM application_events e
  WHERE e.workspace_id = a.workspace_id AND e.application_id = a.id
) t ON true
JOIN jobs j ON j.id = a.job_id
LEFT JOIN job_facts f ON f.job_id = j.id
WHERE a.workspace_id = %(ws)s AND (a.created_at >= %(since)s OR t.sent >= %(since)s)
""".replace("{reply_event}", REPLY_EVENT)


async def applications(
    conn: AsyncConnection, workspace_id: UUID, since: datetime
) -> list[dict[str, Any]]:
    """Applications saved or sent since `since`, with when each was sent and first reached a
    reply, an interview and an offer (null = not yet)."""
    params = {
        "ws": workspace_id,
        "since": since,
        "not_sent": NOT_SENT,
        "reply": REPLY,
        "interview": INTERVIEW,
        "offer": OFFER,
    }
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_QUERY, params)
        return await cur.fetchall()

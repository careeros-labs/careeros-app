"""What CareerOS did on its own (careeros-architecture product/requirements.md CO-UX-01 and
CO-TRK-06): stage moves made from a mail, and jobs Autopilot prepared or skipped for safety. What
the person did themself is left out; their own actions are in the timeline."""

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.activity.schemas import ActivityFeedOut, ActivityItemOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

UNDO_DAYS = 30

# A mail's move can be undone with undoMailMove under its rule (mail/repo.py _MOVE): the mail is
# still kept and linked, at most 30 days old, and still the application's last move. A captured
# job has no shared company; it shows the name its page gave.
_FEED = """
(SELECT 'stage_moved' AS kind, e.at, e.id AS event_id, a.id AS application_id, a.job_id,
        j.title AS job_title,
        coalesce(c.name, f.facts->'company_as_given'->>'value') AS company_name,
        e.from_stage, e.to_stage, m.id AS mail_id, NULL AS reason,
        (m.id IS NOT NULL AND e.at > now() - make_interval(days => %(undo_days)s)
         AND NOT EXISTS (SELECT 1 FROM application_events l
                          WHERE l.workspace_id = e.workspace_id
                            AND l.application_id = e.application_id
                            AND l.type = 'stage_changed' AND (l.at, l.id) > (e.at, e.id)))
          AS undoable,
        NULL::uuid AS decision_id
   FROM application_events e JOIN applications a ON a.id = e.application_id
   -- The mail that made the move, still kept and still linked to this application.
   LEFT JOIN mail_messages m ON m.workspace_id = e.workspace_id
    AND m.id = (e.data->>'mail_id')::uuid AND m.application_id = e.application_id
   JOIN jobs j ON j.id = a.job_id LEFT JOIN companies c ON c.id = j.company_id
   LEFT JOIN job_facts f ON f.job_id = j.id
  WHERE a.workspace_id = %(ws)s AND a.user_id = %(me)s
    AND e.actor = 'system' AND e.type = 'stage_changed'
  ORDER BY e.at DESC LIMIT %(limit)s)
UNION ALL
(SELECT CASE WHEN r.state = 'skipped' THEN 'run_skipped' ELSE 'run_prepared' END, r.updated_at,
        NULL, NULL, r.job_id, j.title, coalesce(c.name, f.facts->'company_as_given'->>'value'),
        NULL, NULL, NULL, r.reason, false, d.id
   FROM autopilot_runs r JOIN jobs j ON j.id = r.job_id
   LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id
   -- CO-FND-05: the latest kept reason for this job ("Why?").
   LEFT JOIN LATERAL (SELECT id FROM decision_log
                       WHERE workspace_id = r.workspace_id AND user_id = r.user_id
                         AND subject_type = 'job' AND subject_id = r.job_id
                       ORDER BY at DESC LIMIT 1) d ON true
  WHERE r.workspace_id = %(ws)s AND r.user_id = %(me)s
    AND (r.state IN ('ready_for_you', 'needs_you')
         OR (r.state = 'skipped' AND r.skipped_from IS NULL))
  ORDER BY r.updated_at DESC LIMIT %(limit)s)
ORDER BY at DESC LIMIT %(limit)s
"""


def _stage(name: str | None) -> str:
    return (name or "").replace("_", " ").capitalize()


def _item(row: dict[str, Any]) -> ActivityItemOut:
    kind, title = row["kind"], row["job_title"]
    if kind == "stage_moved":
        text = f"Moved {title} from {_stage(row['from_stage'])} to {_stage(row['to_stage'])}"
        mail = row["mail_id"]
        return ActivityItemOut(
            **row,
            text=text + (" after a mail" if mail else ""),
            proof=f"/inbox?mail={mail}" if mail else "/applications",
            undo="undo_move" if row["undoable"] else "cannot_undo",
        )
    return ActivityItemOut(
        **row,
        text=f"{title}: {row['reason']}",
        proof="/autopilot",
        undo="cannot_undo" if kind == "run_skipped" else "none",
    )


async def feed(pool: AsyncConnectionPool, who: Principal, limit: int) -> ActivityFeedOut:
    params = {"ws": who.workspace_id, "me": who.user_id, "limit": limit, "undo_days": UNDO_DAYS}
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(_FEED, params)
        rows = await cur.fetchall()
    return ActivityFeedOut(items=[_item(row) for row in rows])

"""Reads the person's application, its posting copy from applying and the job as it is now. The
posting copy is public job text kept unsealed (receipts/); only key-field quotes leave here."""

import json
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.editwatch.compare import posting_changes
from careeros_api.editwatch.schemas import PostingChangesOut
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError

_QUERY = """
SELECT coalesce(a.applied_at, r.happened_at) AS applied_at, j.title, j.raw_text, j.status,
       j.last_seen_at, r.body,
       -- Unknown while paused, and after a resume until a good read no longer lists the job.
       CASE WHEN b.status = 'paused'
              OR (b.id IS NOT NULL AND j.status = 'expired'
                  AND (b.last_ok_at IS NULL OR b.last_ok_at <= j.last_seen_at))
            THEN coalesce(b.last_ok_at, j.last_seen_at) END AS board_unchecked_since
FROM applications a
JOIN jobs j ON j.id = a.job_id
LEFT JOIN boards b ON b.id = j.board_id
LEFT JOIN application_receipts r
  ON r.application_id = a.id AND r.workspace_id = a.workspace_id AND r.automatic
WHERE a.workspace_id = %s AND a.user_id = %s AND a.id = %s
"""


async def changes_since_applying(
    pool: AsyncConnectionPool, who: Principal, application_id: UUID
) -> PostingChangesOut:
    async with (
        scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn,
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(_QUERY, (who.workspace_id, who.user_id, application_id))
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError
    copy = json.loads(bytes(row["body"])) if row["body"] is not None else None
    unchecked = row["board_unchecked_since"]
    found = posting_changes(
        copy,
        row["title"],
        row["raw_text"] or "",
        row["status"],
        board_unchecked=unchecked is not None,
    )
    return PostingChangesOut(
        has_copy=found is not None,
        applied_at=row["applied_at"],
        checked_at=row["last_seen_at"],
        board_unchecked_since=unchecked,
        changes=found or [],
    )

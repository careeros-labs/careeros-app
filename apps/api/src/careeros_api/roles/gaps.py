"""CO-EVAL-06: what the person said about a gap, kept in the append-only action log, and the
must-haves most of their own jobs ask for that they cannot prove yet. Rules only, no AI."""

from collections import Counter
from typing import Any
from uuid import UUID

import anyio
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.jobs.repo import get_job
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import NotFoundError
from careeros_api.profile import default_preferences
from careeros_api.roles.rubric import build_rubric
from careeros_api.roles.schemas import (
    GapActionIn,
    GapActionListOut,
    GapActionOut,
    TopGapOut,
    TopGapsOut,
)

TOP = 5
# shortcut: the newest 100 saved or applied jobs; enough until someone tracks far more.
MAX_JOBS = 100

# The newest choice per priority name; the log keeps every one.
_CHOICES = """
SELECT DISTINCT ON (data->>'name') data->>'name' AS name, data->>'action' AS action,
       occurred_at AS at
FROM action_events
WHERE type = 'gap.action' AND workspace_id = app_workspace_id() AND user_id = app_user_id()
  AND (%(job)s::uuid IS NULL OR job_id = %(job)s::uuid)
ORDER BY data->>'name', occurred_at DESC, id DESC
"""


async def _choices(conn: AsyncConnection, job_id: UUID | None) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_CHOICES, {"job": job_id})
        return await cur.fetchall()


async def act(
    pool: AsyncConnectionPool, who: Principal, job_id: UUID, body: GapActionIn
) -> GapActionOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await get_job(conn, job_id) is None:  # also a job this person may not see
            raise NotFoundError
        await activity.record(
            conn, "gap.action", job_id=job_id, data={"name": body.name, "action": body.action}
        )
        newest = next(c for c in await _choices(conn, job_id) if c["name"] == body.name)
    return GapActionOut(**newest)


async def choices(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> GapActionListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await get_job(conn, job_id) is None:
            raise NotFoundError
        rows = await _choices(conn, job_id)
    return GapActionListOut(items=[GapActionOut(**r) for r in rows])


async def top(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> TopGapsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT job_id FROM applications WHERE workspace_id = %s AND user_id = %s"
            " AND archived_at IS NULL ORDER BY stage_changed_at DESC, id DESC LIMIT %s",
            (who.workspace_id, who.user_id, MAX_JOBS),
        )
        rows = [row for (job_id,) in await cur.fetchall() if (row := await get_job(conn, job_id))]
        # Across all jobs: a name the person said is not for them is not pushed at them again.
        dropped = {c["name"] for c in await _choices(conn, None) if c["action"] == "not_for_me"}
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
    bank = await list_evidence(pool, kek, who)
    mine = [s for s in prefs.get("skills") or [] if isinstance(s, str)]
    titles = [t for t in prefs.get("titles") or [] if isinstance(t, str)]

    def count() -> Counter[str]:
        missing: Counter[str] = Counter()
        for row in rows:
            rubric = build_rubric(row, titles, mine, bank.items)
            missing.update(
                {p.name for p in rubric.priorities if p.need == "must" and p.proof == "none"}
            )
        return missing

    # Pure CPU: off the event loop, so other requests keep moving.
    missing = await anyio.to_thread.run_sync(count)
    ranked = sorted(
        ((name, n) for name, n in missing.items() if name not in dropped),
        key=lambda item: (-item[1], item[0]),
    )
    return TopGapsOut(
        items=[TopGapOut(name=name, jobs=n) for name, n in ranked[:TOP]], jobs_checked=len(rows)
    )

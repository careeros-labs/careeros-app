"""Follow-ups due and "maybe ghosted" suggestions, from the days of silence on each application.

Ported from careeros careeros/applications/workflow.py (due_date: 7 days after applying, one
nudge, a real reply stops it). Silence = no timeline row (a snooze does not count) and no interview
round starting later. "Maybe ghosted" is only ever a suggestion; it never moves the stage.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import jobs_of
from careeros_api.followups import repo
from careeros_api.followups.schemas import (
    FollowUpListOut,
    FollowUpOut,
    FollowUpReason,
    FollowUpWaits,
)
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx

FOLLOW_UP_STAGES = ("applied", "submitted_by_vendor", "screening")
GHOST_STAGES = (*FOLLOW_UP_STAGES, "assessment", "interview")


def due(
    row: dict[str, Any], today: date, follow_up_days: int, ghost_days: int
) -> tuple[FollowUpReason, date] | None:
    """The reason and the day it became due, or None. Long silence wins over a follow-up."""
    # shortcut: days are counted in UTC; use the person's time zone once profiles keep one.
    last = row["last_activity_at"].astimezone(UTC).date()
    snoozed = row["snoozed_until"] or date.min
    on = max(last + timedelta(days=ghost_days), snoozed)
    if row["stage"] in GHOST_STAGES and on <= today:
        return "maybe_ghosted", on
    on = max(last + timedelta(days=follow_up_days), snoozed)
    if row["stage"] in FOLLOW_UP_STAGES and not row["answered"] and on <= today:
        return "follow_up", on
    return None


async def follow_ups_due(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, today: date
) -> list[FollowUpOut]:
    """The person's follow-ups and "maybe ghosted" suggestions due on `today`, oldest first."""
    waits = await _waits(conn, workspace_id, user_id)
    found = []
    for row in await repo.activity(conn, workspace_id, user_id, list(GHOST_STAGES)):
        hit = due(row, today, waits.follow_up_days, waits.ghost_days)
        if hit:
            found.append((hit, row))
    jobs = await jobs_of(conn, workspace_id, [row["id"] for _, row in found])
    items = [
        FollowUpOut(
            application_id=row["id"],
            stage=row["stage"],
            job=jobs[row["id"]],
            reason=reason,
            due_on=on,
            last_activity_at=row["last_activity_at"],
        )
        for (reason, on), row in found
    ]
    return sorted(items, key=lambda item: (item.due_on, item.application_id))


async def list_due(pool: AsyncConnectionPool, who: Principal) -> FollowUpListOut:
    today = datetime.now(UTC).date()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        items = await follow_ups_due(conn, who.workspace_id, who.user_id, today)
    return FollowUpListOut(items=items)


async def get_waits(pool: AsyncConnectionPool, who: Principal) -> FollowUpWaits:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _waits(conn, who.workspace_id, who.user_id)


async def put_waits(
    pool: AsyncConnectionPool, who: Principal, body: FollowUpWaits
) -> FollowUpWaits:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.save_waits(conn, who.workspace_id, who.user_id, body.model_dump())
    return body


async def _waits(conn: AsyncConnection, workspace_id: UUID, user_id: UUID) -> FollowUpWaits:
    row = await repo.waits(conn, workspace_id, user_id)
    return FollowUpWaits.model_validate(row) if row else FollowUpWaits()

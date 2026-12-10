"""Pending actions (book CO-AI-06, api.md §11.4): an assistant proposes, only the person commits.
Approving runs the tracker's own code as the person, in the same transaction as the decision, so
it runs once or not at all. They expire 24 hours after the proposal (the table's default; book
api.md §12.6 and the pending_action_expired error)."""

from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ValidationError

from careeros_api import activity
from careeros_api.applications import EventIn, add_event_in, move_in, save_job_in
from careeros_api.identity import Principal
from careeros_api.live import publish
from careeros_api.pending_actions import repo
from careeros_api.pending_actions.schemas import (
    PAYLOADS,
    PendingActionIn,
    PendingActionListOut,
    PendingActionMoveStage,
    PendingActionOut,
    PendingActionSnooze,
)
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    IdempotencyKeyReusedError,
    NotFoundError,
    PendingActionDecidedError,
    PendingActionExpiredError,
    PendingActionInvalidError,
    PendingActionTargetGoneError,
)

# shortcut: the list shows the newest 100 and has no pages; add a cursor if people get more.
MAX_SHOWN = 100


async def propose(
    pool: AsyncConnectionPool, who: Principal, asked: PendingActionIn
) -> PendingActionOut:
    """For code only (the assistant's propose tools later); there is no public POST. 404 when the
    person cannot see the target."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        action_id = await repo.add(conn, who, asked)
        row = await repo.lock(conn, who, action_id)
        if row is None or row["title"] is None:
            raise NotFoundError  # the insert is rolled back
        data = {"action_id": str(action_id)}
        await publish(conn, who.workspace_id, who.user_id, "pending_action.created", data)
    return _out(row)


async def waiting(pool: AsyncConnectionPool, who: Principal) -> PendingActionListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.expire_old(conn, who)
        rows = await repo.waiting(conn, who, MAX_SHOWN)
    return PendingActionListOut(items=[_out(row) for row in rows])


async def confirm(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, action_id: UUID, key: UUID
) -> tuple[PendingActionOut, bool]:
    """Returns the action and whether this call approved it; the same key again gives the same
    answer. A target gone or changed meanwhile refuses, and nothing runs. A stored request that no
    longer passes its kind's rules (a reminder day that came while it waited) is marked expired
    before the refusal, so it leaves the list."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.lock(conn, who, action_id)
        if row is None:
            raise NotFoundError
        if row["status"] == "confirmed" and row["decided_key"] == key:
            return _out(row), False
        _still_open(row)
        if await repo.key_used_elsewhere(conn, who, action_id, key):
            raise IdempotencyKeyReusedError
        try:
            payload = PAYLOADS[row["kind"]].model_validate(row["payload"])
        except ValidationError:
            # Committed with this transaction; the refusal is raised after it.
            await repo.decide(conn, who, action_id, "expired", None)
        else:
            try:
                await _carry_out(conn, kek, who, row, payload)
            except NotFoundError:
                raise PendingActionTargetGoneError from None
            return await _decide(conn, who, row, "confirmed", key), True
    if row["kind"] == "snooze_follow_up":
        raise PendingActionExpiredError
    raise PendingActionInvalidError


async def reject(pool: AsyncConnectionPool, who: Principal, action_id: UUID) -> PendingActionOut:
    """Nothing runs; only the action is marked."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.lock(conn, who, action_id)
        if row is None:
            raise NotFoundError
        _still_open(row)
        return await _decide(conn, who, row, "rejected", None)


async def export_pending(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await repo.every(conn, who)


def _still_open(row: dict[str, Any]) -> None:
    if row["status"] == "expired" or (row["status"] == "pending" and row["lapsed"]):
        raise PendingActionExpiredError
    if row["status"] != "pending":
        raise PendingActionDecidedError


async def _carry_out(
    conn: AsyncConnection, kek: Kek, who: Principal, row: dict[str, Any], payload: BaseModel
) -> None:
    """The same calls as the person's own Save, stage move and "remind me on"."""
    target = row["target_id"]
    if isinstance(payload, PendingActionMoveStage):
        await move_in(conn, who, target, payload.version, payload.stage)
    elif isinstance(payload, PendingActionSnooze):
        body = EventIn(type="follow_up_snoozed", remind_on=payload.remind_on)
        await add_event_in(conn, kek, who, target, body, None)
    else:
        await save_job_in(conn, who, target)


async def _decide(
    conn: AsyncConnection, who: Principal, row: dict[str, Any], status: str, key: UUID | None
) -> PendingActionOut:
    await repo.decide(conn, who, row["id"], status, key)
    on_job = row["kind"] == "save_job"
    await activity.record(
        conn,
        "pending.confirmed" if status == "confirmed" else "pending.rejected",
        job_id=row["target_id"] if on_job else None,
        application_id=None if on_job else row["target_id"],
        data={"pending_action_id": str(row["id"]), "kind": row["kind"]},
    )
    decided = await repo.lock(conn, who, row["id"])
    if decided is None:
        raise RuntimeError("pending action vanished while deciding")
    return _out(decided)


def _out(row: dict[str, Any]) -> PendingActionOut:
    return PendingActionOut(
        id=row["id"],
        kind=row["kind"],
        summary=_summary(row),
        proposed_by=row["proposed_by"],
        reason=row["reason"],
        status=row["status"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        decided_at=row["decided_at"],
    )


def _summary(row: dict[str, Any]) -> str:
    """What will happen, built only from the typed fields and the person's own records, never
    from the proposer's words. Plain strings here: move to notify.messages.render when CO-NTF-05
    lands."""
    what = row["title"] or "a job that is no longer there"
    if row["title"] and row["company_name"]:
        what = f"{row['title']} at {row['company_name']}"
    payload = row["payload"]
    if row["kind"] == "save_job":
        return f"Save {what} to your list"
    if row["kind"] == "move_stage":
        return f"Move {what} to {payload['stage'].replace('_', ' ').capitalize()}"
    return f"Remind you about {what} on {payload['remind_on']}"

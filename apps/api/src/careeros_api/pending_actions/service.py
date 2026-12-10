"""Pending actions (book CO-AI-06, api.md §11.4): an assistant proposes, only the person commits.
Approving runs the tracker's own code as the person, in the same transaction as the decision, so
it runs once or not at all. They expire 24 hours after the proposal (the table's default; book
api.md §12.6 and the pending_action_expired error)."""

from contextlib import suppress
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ValidationError

from careeros_api import activity
from careeros_api.applications import (
    EventIn,
    add_event_in,
    applications_by_id,
    change_stage,
    move_in,
    save_job_in,
    unsave_in,
)
from careeros_api.identity import Principal
from careeros_api.live import publish
from careeros_api.pending_actions import repo
from careeros_api.pending_actions.schemas import (
    PAYLOADS,
    UNDO_STATES,
    AssistantChangeListOut,
    AssistantChangeOut,
    MoveStageUndo,
    PendingActionIn,
    PendingActionListOut,
    PendingActionMoveStage,
    PendingActionOut,
    PendingActionSnooze,
    SaveJobUndo,
)
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    CannotUndoError,
    ConflictError,
    IdempotencyKeyReusedError,
    NotFoundError,
    PendingActionDecidedError,
    PendingActionExpiredError,
    PendingActionInvalidError,
    PendingActionTargetGoneError,
    UndoWindowPassedError,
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
                undo_state = await _carry_out(conn, kek, who, row, payload)
            except NotFoundError:
                raise PendingActionTargetGoneError from None
            await repo.remember_undo(conn, who, action_id, undo_state)
            return await _decide(conn, who, row, "confirmed", key), True
    if row["kind"] == "snooze_follow_up":
        raise PendingActionExpiredError
    raise PendingActionInvalidError


async def changes(pool: AsyncConnectionPool, who: Principal) -> AssistantChangeListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.changes(conn, who, MAX_SHOWN)
    return AssistantChangeListOut(items=[_change(row) for row in rows])


async def undo(
    pool: AsyncConnectionPool, who: Principal, action_id: UUID, key: UUID
) -> tuple[AssistantChangeOut, bool]:
    """Runs the inverse of what the approval ran, within 24 hours of it (book CO-UX-07). Returns
    the change and whether this call undid it; the same key again gives the same answer. Only an
    approved change is one: anything else is 404."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.lock(conn, who, action_id)
        if row is None or row["status"] not in ("confirmed", "undone"):
            raise NotFoundError
        if row["status"] == "undone" and row["undone_key"] == key:
            return _change(row), False
        # A key is one request: never reuse it for a second change, nor this change's approval.
        if key == row["decided_key"] or await repo.key_used_elsewhere(conn, who, action_id, key):
            raise IdempotencyKeyReusedError
        if row["status"] == "undone":
            raise PendingActionDecidedError
        if not row["in_undo_window"]:
            raise UndoWindowPassedError
        state = _undo_state(row)
        if state is None:
            raise CannotUndoError
        await _reverse(conn, who, row["target_id"], state)
        await repo.mark_undone(conn, who, action_id, key)
        on_job = row["kind"] == "save_job"
        await activity.record(
            conn,
            "pending.undone",
            job_id=row["target_id"] if on_job else None,
            application_id=None if on_job else row["target_id"],
            data={"pending_action_id": str(action_id), "kind": row["kind"]},
        )
        undone = await repo.lock(conn, who, action_id)
        if undone is None:
            raise RuntimeError("pending action vanished while undoing")
        return _change(undone), True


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
) -> dict[str, Any]:
    """The same calls as the person's own Save, stage move and "remind me on". Returns what an
    undo needs to put things back."""
    target = row["target_id"]
    if isinstance(payload, PendingActionMoveStage):
        before = (await applications_by_id(conn, who.workspace_id, [target])).get(target)
        if before is None:
            raise NotFoundError
        # Versions only grow, so a match here and under move_in's lock means the stage read is
        # still the one being replaced.
        if before.version != payload.version:
            raise ConflictError
        await move_in(conn, who, target, payload.version, payload.stage)
        after = (await applications_by_id(conn, who.workspace_id, [target]))[target]
        return {"from_stage": before.stage, "version": after.version}
    if isinstance(payload, PendingActionSnooze):
        body = EventIn(type="follow_up_snoozed", remind_on=payload.remind_on)
        event, _ = await add_event_in(conn, kek, who, target, body, None)
        return {"event_id": str(event.id)}
    application_id, created = await save_job_in(conn, who, target)
    return {"application_id": str(application_id), "created": created}


def _undo_state(row: dict[str, Any]) -> Any:
    """The kept "before" facts, checked again by kind; None when they do not fit (then no undo)."""
    try:
        return UNDO_STATES[row["kind"]].model_validate(row["undo_state"])
    except KeyError, ValidationError:
        return None


async def _reverse(conn: AsyncConnection, who: Principal, target: UUID, state: Any) -> None:
    """The person's own unsave or stage move. A snooze needs no write: marking the action undone
    makes follow-ups skip its reminder row."""
    if isinstance(state, MoveStageUndo):
        result = await change_stage(conn, who.workspace_id, target, state.version, state.from_stage)
        if result == "stale":  # the person changed it since; theirs wins
            raise ConflictError
        if result == "missing":
            raise PendingActionTargetGoneError
    elif isinstance(state, SaveJobUndo) and state.created:
        with suppress(NotFoundError):  # unsaved by the person already: the state before
            await unsave_in(conn, who, state.application_id)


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


def _change(row: dict[str, Any]) -> AssistantChangeOut:
    can_undo = row["status"] == "confirmed" and row["in_undo_window"]
    return AssistantChangeOut(
        id=row["id"],
        kind=row["kind"],
        summary=_summary(row, done=True),
        proposed_by=row["proposed_by"],
        reason=row["reason"],
        status=row["status"],
        decided_at=row["decided_at"],
        undo_until=row["undo_until"],
        can_undo=can_undo and _undo_state(row) is not None,
    )


_WORDS = {
    "save_job": ("Save {what} to your list", "Saved {what} to your list"),
    "move_stage": ("Move {what} to {stage}", "Moved {what} to {stage}"),
    "snooze_follow_up": (
        "Remind you about {what} on {day}",
        "Set a reminder about {what} for {day}",
    ),
}


def _summary(row: dict[str, Any], done: bool = False) -> str:
    """What will happen, built only from the typed fields and the person's own records, never
    from the proposer's words. Plain strings here: move to notify.messages.render when CO-NTF-05
    lands."""
    what = row["title"] or "a job that is no longer there"
    if row["title"] and row["company_name"]:
        what = f"{row['title']} at {row['company_name']}"
    payload = row["payload"]
    stage = str(payload.get("stage", "")).replace("_", " ").capitalize()
    return _WORDS[row["kind"]][done].format(what=what, stage=stage, day=payload.get("remind_on"))

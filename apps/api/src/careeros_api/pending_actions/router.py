from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.pending_actions import service
from careeros_api.pending_actions.schemas import (
    AssistantChangeListOut,
    AssistantChangeOut,
    PendingActionListOut,
    PendingActionOut,
)
from careeros_api.platform.errors import ErrorOut, IdempotencyKeyRequiredError

router = APIRouter(
    prefix="/api/v1/pending-actions",
    tags=["pending-actions"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listPendingActions")
async def list_pending_actions(request: Request, who: Reader) -> PendingActionListOut:
    """Changes an assistant proposed that wait for your OK, newest first (at most 100). Each
    expires 24 hours after it was proposed; expired ones are left out."""
    return await service.waiting(request.app.state.pool, who)


@router.post(
    "/{action_id}/confirm",
    operation_id="confirmPendingAction",
    responses={400: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
async def confirm_pending_action(
    action_id: UUID,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> PendingActionOut:
    """Do it, as if you had done it yourself (cookie + CSRF + Idempotency-Key). The same key again
    gives the same answer with Idempotent-Replayed: true; a key used for another action is 422
    idempotency_key_reused. 409 pending_action_decided (answered already), pending_action_expired
    (also a reminder day that has come), pending_action_invalid, pending_action_target_gone (the
    job or application is gone), or conflict (the application changed since it was proposed);
    then nothing ran."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    state = request.app.state
    action, new = await service.confirm(state.pool, state.kek, who, action_id, idempotency_key)
    if not new:
        response.headers["Idempotent-Replayed"] = "true"
    return action


@router.post("/{action_id}/reject", operation_id="rejectPendingAction")
async def reject_pending_action(action_id: UUID, request: Request, who: Writer) -> PendingActionOut:
    """Say no (cookie + CSRF); nothing else changes. 409 when answered already or expired."""
    return await service.reject(request.app.state.pool, who, action_id)


# The book's path for the same rows once approved (architecture/api.md §12.6).
changes_router = APIRouter(
    prefix="/api/v1/assistant/changes",
    tags=["pending-actions"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
    },
)


@changes_router.get("", operation_id="listAssistantChanges")
async def list_assistant_changes(request: Request, who: Reader) -> AssistantChangeListOut:
    """What your assistant changed: the actions you approved in the last 7 days (and those you
    undid), newest first, at most 100. can_undo until undo_until, 24 hours after approval."""
    return await service.changes(request.app.state.pool, who)


@changes_router.post(
    "/{action_id}/undo",
    operation_id="undoAssistantChange",
    responses={400: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
async def undo_assistant_change(
    action_id: UUID,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> AssistantChangeOut:
    """Put things back as they were before you approved it (cookie + CSRF + Idempotency-Key): a
    job the approval saved is unsaved, a stage goes back, a reminder no longer counts. The same key
    again gives the same answer with Idempotent-Replayed: true; a key already used to approve or
    undo another change, or to approve this one, is 422 idempotency_key_reused. 409
    undo_window_passed after 24 hours; conflict when the application changed since;
    application_has_history when the saved job has history now; cannot_undo;
    pending_action_decided when undone already. Nothing changes then.
    404 for anything not approved."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    change, new = await service.undo(request.app.state.pool, who, action_id, idempotency_key)
    if not new:
        response.headers["Idempotent-Replayed"] = "true"
    return change

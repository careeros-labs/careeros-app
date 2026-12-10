from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from careeros_api.autopilot import service
from careeros_api.autopilot.schemas import (
    AutopilotSettingsIn,
    AutopilotSettingsOut,
    BatchProgressOut,
    PauseIn,
    PrepareOut,
    PreparePlanOut,
    PrepareSelectedIn,
    RunListOut,
    RunOut,
    RunReviewOut,
    RunState,
    RunUpdateIn,
    SelectedIn,
    SelectedPreviewOut,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut, IdempotencyKeyRequiredError
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT
from careeros_api.platform.versions import required_version

router = APIRouter(
    prefix="/api/v1/autopilot",
    tags=["autopilot"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
IfMatch = Annotated[
    str, Header(max_length=20, description='The ETag you loaded, e.g. "3"; an older one gives 409')
]


@router.get("/settings", operation_id="getAutopilotSettings")
async def get_settings(request: Request, who: Reader) -> AutopilotSettingsOut:
    """The defaults (mode off) until the person saves their own."""
    return await service.get_settings(request.app.state.pool, who)


@router.put("/settings", operation_id="putAutopilotSettings")
async def put_settings(
    body: AutopilotSettingsIn, request: Request, who: Writer
) -> AutopilotSettingsOut:
    """Replaces every setting; a field left out gets its default."""
    return await service.put_settings(request.app.state.pool, who, body)


@router.post("/pause", operation_id="pauseAutopilot")
async def pause(body: PauseIn, request: Request, who: Writer) -> AutopilotSettingsOut:
    """Prepare makes nothing new up to and including this day; null ends the pause."""
    return await service.pause(request.app.state.pool, who, body.until)


@router.get("/runs/prepare/plan", operation_id="getPreparePlan")
async def prepare_plan(request: Request, who: Reader) -> PreparePlanOut:
    """CO-UX-14: before Prepare, the plan: which jobs and why (their fit), which are skipped or
    wait for another day and why, the cap left today and the time it takes. Made by the same code
    as Prepare; makes nothing. Jobs that arrive before you press Prepare can change it."""
    state = request.app.state
    return await service.plan(state.pool, state.kek, who)


@router.post(
    "/runs/prepare", operation_id="prepareAutopilotRuns", responses={400: {"model": ErrorOut}}
)
async def prepare(
    request: Request,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> PrepareOut:
    """Picks today's jobs: fit at or above the minimum, recent, allowed tax term, not applied,
    within the daily and per-company caps. Each becomes a run in ready_for_you (open the apply
    link and submit yourself) or needs_you (a legal question, or no apply link). Possible scams
    and hidden companies become skipped runs with the reason. Nothing new when the mode is off,
    when paused, or with an interview in the next 48 hours: `stopped` says which. Nothing is
    ever submitted. The same Idempotency-Key again returns the first answer's runs."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    state = request.app.state
    return await service.prepare(state.pool, state.kek, who, idempotency_key)


@router.get("/runs", operation_id="listAutopilotRuns")
async def list_runs(
    request: Request,
    who: Reader,
    state: RunState | None = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> RunListOut:
    """Newest first, optionally one state; counts cover every run of the person."""
    return await service.list_runs(request.app.state.pool, who, state, cursor, limit)


@router.patch("/runs/{run_id}", operation_id="updateAutopilotRun")
async def update_run(
    run_id: UUID,
    body: RunUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch,
) -> RunOut:
    """The person's own click: submitted (they applied) or skipped (with an optional reason).
    Submitted also moves the job's application to applied (made if missing; a saved one moves,
    applied or any later stage stays). 409 run_closed when it is already submitted or skipped."""
    changed = await service.change(
        request.app.state.pool, who, run_id, required_version(if_match), body
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed


@router.get("/runs/{run_id}/review", operation_id="getAutopilotRunReview")
async def review_run(run_id: UUID, request: Request, who: Reader) -> RunReviewOut:
    """What applying would use, for the Careful review queue: the resume (a version pinned for
    this company or end client, else your newest upload) and the usual form answers, each from
    your saved answers or left for you (needs_you). Never an AI answer; nothing is submitted, and
    nothing happens if you do nothing."""
    state = request.app.state
    return await service.review(state.pool, state.kek, who, run_id)


@router.post("/runs/{run_id}/undo-skip", operation_id="undoAutopilotSkip")
async def undo_skip(
    run_id: UUID, request: Request, response: Response, who: Writer, if_match: IfMatch
) -> RunOut:
    """Puts a run you skipped back where it was. 409 run_closed for a submitted run or one
    autopilot skipped for your safety; 409 conflict for an older ETag or a run not skipped."""
    changed = await service.undo_skip(
        request.app.state.pool, who, run_id, required_version(if_match)
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed


@router.post("/runs/prepare-selected/preview", operation_id="previewSelectedRuns")
async def preview_selected(body: SelectedIn, request: Request, who: Writer) -> SelectedPreviewOut:
    """CO-APP-06: what preparing these chosen jobs (at most 10) would do to each, and the count
    the person types to confirm. Makes nothing."""
    state = request.app.state
    return await service.preview_selected(state.pool, state.kek, who, body.job_ids)


@router.post(
    "/runs/prepare-selected",
    operation_id="prepareSelectedRuns",
    responses={400: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)
async def prepare_selected(
    body: PrepareSelectedIn,
    request: Request,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> PrepareOut:
    """Prepares the chosen jobs as the preview said, only when typed_count matches (else 422
    count_mismatch). Each run waits in the review list; nothing is ever submitted. The same
    Idempotency-Key again returns the first answer's runs."""
    if idempotency_key is None:
        raise IdempotencyKeyRequiredError
    state = request.app.state
    return await service.prepare_selected(state.pool, state.kek, who, idempotency_key, body)


@router.post("/batches/{batch_key}/undo", operation_id="undoPreparedBatch")
async def undo_batch(batch_key: UUID, request: Request, who: Writer) -> PrepareOut:
    """Takes back every run of this batch (its Idempotency-Key) that still waits for you; a
    submitted run stays submitted."""
    return await service.undo_batch(request.app.state.pool, who, batch_key)


@router.get(
    "/batches/{batch_key}", operation_id="getPreparedBatch", responses={404: {"model": ErrorOut}}
)
async def batch_progress(batch_key: UUID, request: Request, who: Reader) -> BatchProgressOut:
    """CO-UX-14: the true state of a prepared batch (the Idempotency-Key Prepare got): how many
    were sent, still wait for you, or were skipped. Undo batch cancels what still waits."""
    return await service.progress(request.app.state.pool, who, batch_key)

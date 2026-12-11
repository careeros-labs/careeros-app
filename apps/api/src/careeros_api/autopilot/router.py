from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from careeros_api.autopilot import effort, service
from careeros_api.autopilot.schemas import (
    ApplyMetricsOut,
    AutonomyLevelIn,
    AutonomyLevelOut,
    AutonomyLevelsOut,
    AutopilotEffortOut,
    AutopilotEvidenceOut,
    AutopilotSettingsIn,
    AutopilotSettingsOut,
    PauseIn,
    PrepareOut,
    RunListOut,
    RunOut,
    RunReviewOut,
    RunState,
    RunUpdateIn,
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


@router.get("/effort", operation_id="getAutopilotEffort")
async def get_effort(request: Request, who: Reader) -> AutopilotEffortOut:
    """The person's own active minutes today and this week (NFR-12: goal 10 a day)."""
    return await effort.effort(request.app.state.pool, who, datetime.now(UTC))


@router.post("/effort/minute", operation_id="recordActiveMinute", status_code=204)
async def record_active_minute(request: Request, who: Writer) -> None:
    """Counts this minute as active once; more pings in the same minute add nothing."""
    await effort.record(request.app.state.pool, who, datetime.now(UTC))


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


@router.get("/metrics", operation_id="getAutopilotApplyMetrics")
async def apply_metrics(
    request: Request, who: Reader, days: Annotated[int, Query(ge=1, le=90)] = 30
) -> ApplyMetricsOut:
    """Your supervised runs of the last `days` days, by the day each was prepared (UTC) and job
    source: prepared, needed you (by reason), skipped for your safety (by reason), marked
    submitted, and confirmed (a confirmation mail or one you pasted). Counts carry their
    denominator; confirmation_rate only from 10 submitted. There are no automatic submits yet, so
    nothing compares them."""
    return await service.apply_metrics(request.app.state.pool, who, days)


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


@router.get("/evidence", operation_id="getAutopilotEvidence")
async def evidence(request: Request, who: Reader) -> AutopilotEvidenceOut:
    """Read-only evidence for the apply task (CO-AUTO-03/04): runs you submitted, how many were
    clean (no skip of it undone, none of its review answers saved between prepare and submit),
    edited or undone, clean runs in a row toward 30, and why the task would drop a level. Nothing
    here changes what autopilot may do: nothing moves above L1 until the owner decides."""
    return await service.evidence(request.app.state.pool, who)


@router.get("/levels", operation_id="getAutonomyLevels")
async def get_levels(request: Request, who: Reader) -> AutonomyLevelsOut:
    """Each task's level (the default until the person sets one), default and fixed ceiling."""
    return await service.get_levels(request.app.state.pool, who)


@router.put("/levels/{task}", operation_id="setAutonomyLevel")
async def set_level(
    task: str, body: AutonomyLevelIn, request: Request, who: Writer
) -> AutonomyLevelOut:
    """Above the ceiling: 422 level_above_ceiling. Above `allowed` (no promotion yet, CO-AUTO-03):
    422 level_needs_evidence. Unknown task: 404."""
    return await service.set_level(request.app.state.pool, who, task, body.level)

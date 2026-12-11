from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from careeros_api.apply_runs import service
from careeros_api.apply_runs.schemas import (
    ApplyRunListOut,
    ApplyRunOut,
    ApplyRunStartIn,
    ApplyRunSubmittedIn,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1",
    tags=["apply-runs"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
    },
)
Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.post("/applications/{application_id}/runs", operation_id="startApplyRun", status_code=202)
async def start_run(
    application_id: UUID,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
    body: ApplyRunStartIn | None = None,
) -> ApplyRunOut:
    """Starts a run for this application: the record of one apply attempt. Nothing is filled or
    sent for you yet: the run waits in needs_person ("the browser helper fills the form; you
    press Submit") until you say you submitted it or cancel. 409 run_already_open while another
    run of this application is open; 409 review_required (details.lane) when this application's
    lane (direct, vendor_submitted or auto_prepared) has "review before any run" on in the
    autopilot settings (the default) and the body does not say start_now: true; 409
    already_applied (details.application_id) when the person
    already applied to this job or the same posting. Optional Idempotency-Key (a UUID): the same key
    again within 24 hours gives the first run, 202 and Idempotent-Replayed: true; the same key for
    another application is 422 idempotency_key_reused. 404 for anyone else's application."""
    out, replayed = await service.start(
        request.app.state.pool, who, application_id, idempotency_key, bool(body and body.start_now)
    )
    if replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return out


@router.get("/applications/{application_id}/runs", operation_id="listApplyRuns")
async def list_runs(application_id: UUID, request: Request, who: Reader) -> ApplyRunListOut:
    """The runs of this application, newest first (at most 50)."""
    return await service.of_application(request.app.state.pool, who, application_id)


@router.get("/runs/{run_id}", operation_id="getApplyRun")
async def get_run(run_id: UUID, request: Request, who: Reader) -> ApplyRunOut:
    return await service.get(request.app.state.pool, who, run_id)


@router.post("/runs/{run_id}/submitted", operation_id="markApplyRunSubmitted")
async def run_submitted(
    run_id: UUID,
    body: ApplyRunSubmittedIn,
    request: Request,
    response: Response,
    who: Writer,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ApplyRunOut:
    """The person's "Yes, I submitted it" for this run, with optional proof (the confirmation text
    and link). Also moves the application to applied like markApplicationSubmitted. Only ever on
    their click. 409 run_finished when the run already ended. Optional Idempotency-Key (a UUID): the
    same key again within 24 hours gives the same answer, 200 and Idempotent-Replayed: true; the
    same key for another run is 422 idempotency_key_reused."""
    out, replayed = await service.finish(
        request.app.state.pool, who, run_id, "submitted", body, idempotency_key
    )
    if replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return out


@router.post("/runs/{run_id}/cancel", operation_id="cancelApplyRun")
async def cancel_run(run_id: UUID, request: Request, who: Writer) -> ApplyRunOut:
    """Ends an open run without applying; the application keeps its stage. 409 run_finished."""
    return (await service.finish(request.app.state.pool, who, run_id, "cancelled"))[0]

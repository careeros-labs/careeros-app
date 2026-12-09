"""Weekly timesheets per contract."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers import timesheets
from careeros_api.offers.timesheet_schemas import (
    TimesheetIn,
    TimesheetListOut,
    TimesheetOut,
    TimesheetPatch,
)
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/timesheets",
    tags=["offers"],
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


@router.get("", operation_id="listTimesheets")
async def list_timesheets(contract_id: UUID, request: Request, who: Reader) -> TimesheetListOut:
    return await timesheets.list_for(request.app.state.pool, who, contract_id)


@router.post("", operation_id="createTimesheet", status_code=201)
async def create_timesheet(body: TimesheetIn, request: Request, who: Writer) -> TimesheetOut:
    """409 conflict when the contract already has this week; 422 when week_start is not a
    Monday; 404 when the contract is not yours."""
    return await timesheets.create(request.app.state.pool, who, body)


@router.patch("/{timesheet_id}", operation_id="updateTimesheet")
async def update_timesheet(
    timesheet_id: UUID, body: TimesheetPatch, request: Request, who: Writer
) -> TimesheetOut:
    """422 when approved_on would be set without submitted_on, or before it."""
    return await timesheets.update(request.app.state.pool, who, timesheet_id, body)


@router.delete("/{timesheet_id}", operation_id="deleteTimesheet", status_code=204)
async def delete_timesheet(timesheet_id: UUID, request: Request, who: Writer) -> Response:
    await timesheets.delete(request.app.state.pool, who, timesheet_id)
    return Response(status_code=204)

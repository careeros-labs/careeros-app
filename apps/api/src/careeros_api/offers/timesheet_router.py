"""Weekly timesheets per contract. The contract exists so the web app can be built against it;
every call answers 501 until the timesheets behind it are built."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.offers.timesheet_schemas import (
    TimesheetIn,
    TimesheetListOut,
    TimesheetOut,
    TimesheetPatch,
)
from careeros_api.platform.errors import ErrorOut, NotBuiltError

router = APIRouter(
    prefix="/api/v1/timesheets",
    tags=["offers"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
        501: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listTimesheets")
async def list_timesheets(contract_id: UUID, who: Reader) -> TimesheetListOut:
    raise NotBuiltError


@router.post("", operation_id="createTimesheet", status_code=201)
async def create_timesheet(body: TimesheetIn, who: Writer) -> TimesheetOut:
    """409 conflict when the contract already has this week; 422 when week_start is not a
    Monday; 404 when the contract is not yours."""
    raise NotBuiltError


@router.patch("/{timesheet_id}", operation_id="updateTimesheet")
async def update_timesheet(timesheet_id: UUID, body: TimesheetPatch, who: Writer) -> TimesheetOut:
    """422 when approved_on would be set without submitted_on, or before it."""
    raise NotBuiltError


@router.delete("/{timesheet_id}", operation_id="deleteTimesheet", status_code=204)
async def delete_timesheet(timesheet_id: UUID, who: Writer) -> Response:
    raise NotBuiltError

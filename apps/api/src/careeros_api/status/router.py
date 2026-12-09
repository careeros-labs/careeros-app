"""Work permit clocks: /api/v1/me/status."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.status import clocks
from careeros_api.status.schemas import StatusClock, StatusDateIn, StatusKind, StatusOut

router = APIRouter(
    prefix="/api/v1/me/status",
    tags=["status"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="getStatusClocks")
async def get_status(request: Request, who: Reader) -> StatusOut:
    """The person's own permit end dates with days left, worked out on read. Not legal advice."""
    return await clocks.status(request.app.state.pool, request.app.state.kek, who)


@router.put("/{kind}", operation_id="putStatusDate")
async def put_status_date(
    kind: StatusKind, body: StatusDateIn, request: Request, who: Writer
) -> StatusClock:
    """Store or replace one end date, sealed with the person's key. 422 consent_required unless
    consent is true. Saving again confirms the date."""
    return await clocks.put(request.app.state.pool, request.app.state.kek, who, kind, body)


@router.delete("/{kind}", operation_id="deleteStatusDate", status_code=204)
async def delete_status_date(kind: StatusKind, request: Request, who: Writer) -> Response:
    await clocks.delete(request.app.state.pool, who, kind)
    return Response(status_code=204)


@router.delete("", operation_id="deleteStatusDates", status_code=204)
async def delete_status_dates(request: Request, who: Writer) -> Response:
    """Delete every stored date at once."""
    await clocks.delete(request.app.state.pool, who, None)
    return Response(status_code=204)

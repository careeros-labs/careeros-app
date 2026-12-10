from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.availability import service
from careeros_api.availability.schemas import Availability
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/availability",
    tags=["availability"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="getAvailability")
async def get_availability(request: Request, who: Reader) -> Availability:
    """The person's own times for calls; time zone UTC and no windows until saved."""
    return await service.get_availability(request.app.state.pool, who)


@router.put("", operation_id="putAvailability")
async def put_availability(body: Availability, request: Request, who: Writer) -> Availability:
    """Replaces all the person's windows. Interview-scheduling replies offer only these times."""
    return await service.put_availability(request.app.state.pool, who, body)

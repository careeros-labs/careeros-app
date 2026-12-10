"""Events radar: /api/v1/events."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.events import service
from careeros_api.events.schemas import HiringEventIn, HiringEventListOut, HiringEventOut
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/events",
    tags=["events"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listEvents")
async def list_events(request: Request, who: Reader) -> HiringEventListOut:
    """Upcoming events: the ones you added, and hiring events found in your kept job mail (the
    subject only) and in the jobs you track. Rules only; nothing is fetched."""
    return await service.list_events(request.app.state.pool, request.app.state.kek, who)


@router.post("", operation_id="addEvent", status_code=201)
async def add_event(body: HiringEventIn, request: Request, who: Writer) -> HiringEventOut:
    """An event you want to go to. A link must be a public http(s) page; it is shown, never
    opened by CareerOS."""
    return await service.add(request.app.state.pool, who, body)


@router.delete("/{event_id}", operation_id="deleteEvent", status_code=204)
async def delete_event(event_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete(request.app.state.pool, who, event_id)
    return Response(status_code=204)

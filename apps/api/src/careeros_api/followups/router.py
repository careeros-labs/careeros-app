from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.followups import service
from careeros_api.followups.schemas import FollowUpListOut, FollowUpWaits
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/follow-ups",
    tags=["follow-ups"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listFollowUps")
async def list_follow_ups(request: Request, who: Reader) -> FollowUpListOut:
    """Applications to follow up on today, oldest due first. reason follow_up: applied, submitted
    by vendor or screening, quiet for follow_up_days, and no follow-up sent or reply since the
    stage began. reason maybe_ghosted: applied through interview, quiet for ghost_days; only a
    suggestion, the stage changes only when the person moves it (updateApplication). Mark one done
    or snooze it with addApplicationEvent (follow_up_sent, follow_up_snoozed)."""
    return await service.list_due(request.app.state.pool, who)


@router.get("/settings", operation_id="getFollowUpSettings")
async def get_settings(request: Request, who: Reader) -> FollowUpWaits:
    """The person's own waits; 7 and 21 days until changed."""
    return await service.get_waits(request.app.state.pool, who)


@router.put("/settings", operation_id="putFollowUpSettings")
async def put_settings(body: FollowUpWaits, request: Request, who: Writer) -> FollowUpWaits:
    return await service.put_waits(request.app.state.pool, who, body)

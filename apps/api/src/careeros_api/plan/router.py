from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.plan import service
from careeros_api.plan.schemas import FindableIn, WeeklyPlanIn, WeeklyPlanOut
from careeros_api.platform.clock import TimeZone
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/plan",
    tags=["plan"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="getPlan")
async def get_plan(request: Request, who: Reader, tz: TimeZone = "UTC") -> WeeklyPlanOut:
    """Your weekly targets against applications really sent since Monday, today's time budget
    and tasks, the "be findable" reminder, a calm line about silence and rejections, and a weekly
    summary to copy. `tz` (an IANA name such as America/Chicago) sets when your week and day
    start."""
    return await service.plan(request.app.state.pool, who, tz)


@router.put("", operation_id="putPlan")
async def put_plan(
    request: Request, body: WeeklyPlanIn, who: Writer, tz: TimeZone = "UTC"
) -> WeeklyPlanOut:
    """Replaces the whole plan. Tasks are saved for today in `tz`; a new day starts empty."""
    return await service.save(request.app.state.pool, who, tz, body)


@router.post("/findable", operation_id="markFindable")
async def mark_findable(
    request: Request, body: FindableIn, who: Writer, tz: TimeZone = "UTC"
) -> WeeklyPlanOut:
    """done: you refreshed your job-board profiles; the reminder comes back in 14 days.
    snooze: ask again in 7 days."""
    return await service.findable(request.app.state.pool, who, tz, body.action)

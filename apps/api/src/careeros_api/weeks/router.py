from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.weeks import service
from careeros_api.weeks.service import WeeksRhythmOut

router = APIRouter(prefix="/api/v1/weeks", tags=["weeks"], responses={401: {"model": ErrorOut}})


@router.get("/rhythm", operation_id="getWeeksRhythm")
async def get_rhythm(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> WeeksRhythmOut:
    """The last 4 weeks: which the person reviewed. A paused week never counts against."""
    return await service.rhythm(request.app.state.pool, who)


@router.post("/{week_start}/reviewed", operation_id="markWeekReviewed")
async def mark_reviewed(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)], week_start: date
) -> WeeksRhythmOut:
    """The person opened the weekly review and pressed Done. week_start is that week's Monday."""
    return await service.mark(request.app.state.pool, who, week_start, paused=False)


@router.post("/{week_start}/paused", operation_id="markWeekPaused")
async def mark_paused(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)], week_start: date
) -> WeeksRhythmOut:
    """A week the person chose to skip (a holiday, a break). It never counts against."""
    return await service.mark(request.app.state.pool, who, week_start, paused=True)

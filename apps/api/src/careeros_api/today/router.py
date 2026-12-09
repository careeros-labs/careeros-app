from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.today import service
from careeros_api.today.schemas import TodayOut

router = APIRouter(prefix="/api/v1", tags=["today"], responses={401: {"model": ErrorOut}})


@router.get("/today", operation_id="getToday")
async def get_today(request: Request, who: Annotated[Principal, Depends(signed_in)]) -> TodayOut:
    """What to do today, in one answer: follow-ups due, new strong matches and saved jobs
    waiting, each list capped, with the full counts. Only this workspace's own data."""
    return await service.today(request.app.state.pool, request.app.state.kek, who)

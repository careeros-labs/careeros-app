from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.usage import service
from careeros_api.usage.schemas import UsageLeftOut

router = APIRouter(
    prefix="/api/v1/usage",
    tags=["usage"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)
Reader = Annotated[Principal, Depends(signed_in)]


@router.get("/today", operation_id="getUsageLeftToday")
async def get_usage_left_today(who: Reader, request: Request) -> UsageLeftOut:
    """Each free daily limit with what was used today and when it starts again."""
    return await service.left_today(request.app.state.pool, request.app.state.settings, who)

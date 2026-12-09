from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.insights import service
from careeros_api.insights.schemas import InsightsOut, Period
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/insights",
    tags=["insights"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)


@router.get("", operation_id="getInsights")
async def get_insights(
    request: Request, who: Annotated[Principal, Depends(signed_in)], days: Period = Period.month
) -> InsightsOut:
    """Your own numbers for the last 7, 30 or 90 days. Rates count applications sent in the
    period (by the day they were sent); `saved` counts jobs saved in it. A rate is a percent only
    from 30 applications, with a 95% range from 5; below that only "x of n". A rate is final only
    when every case is 30 days old (60 for offers), so with 7 or 30 days most rates are still open
    and replied-by-day is often "0 of 0"; 90 days gives settled numbers. A stage counts once it was
    reached, even if a mis-click was undone later."""
    return await service.insights(request.app.state.pool, who, int(days))

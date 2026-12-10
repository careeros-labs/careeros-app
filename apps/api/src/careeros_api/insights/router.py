from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.insights import service, signals, skill_return, whatif
from careeros_api.insights.schemas import (
    InsightsOut,
    Period,
    SignalOutcomesOut,
    SkillReturnOut,
    WhatIfOut,
)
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


@router.get("/what-if", operation_id="getWhatIf")
async def get_what_if(request: Request, who: Annotated[Principal, Depends(signed_in)]) -> WhatIfOut:
    """How many more strong matches (excellent or good fit) the last 7 days of jobs would give if
    one saved preference were looser: workplace, job type, tax term, level or 10% lower pay. Read
    only: it scores a copy and saves nothing."""
    return await whatif.what_if(request.app.state.pool, request.app.state.kek, who)


@router.get("/skill-return", operation_id="getSkillReturn")
async def get_skill_return(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    skill: Annotated[str, Query(min_length=1, max_length=100)],
) -> SkillReturnOut:
    """For one skill from the skills dictionary (any capitals; another word is 422
    validation_failed): how many more of the last 60 days of jobs would be strong matches if your
    profile had it with a proven story, and the pay those jobs state. Read only: it scores a copy
    and saves nothing."""
    return await skill_return.skill_return(
        request.app.state.pool, request.app.state.kek, who, skill
    )


@router.get("/signals", operation_id="getSignalOutcomes")
async def get_signal_outcomes(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    days: Period = Period.quarter,
) -> SignalOutcomesOut:
    """For each signal a job showed (fit, sponsorship in the posting, who posted it): the replies,
    interviews and offers that followed the applications you sent. Read only."""
    return await signals.signal_outcomes(
        request.app.state.pool, request.app.state.kek, who, int(days)
    )

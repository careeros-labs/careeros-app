"""Channel shares: /api/v1/insights/channels."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.channels import service
from careeros_api.channels.schemas import ChannelsOut, PlanIn, PlanOut
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/insights/channels",
    tags=["insights"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)


@router.get("", operation_id="getChannelShares")
async def get_channels(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> ChannelsOut:
    """Applications and answers per channel in the last 56 days (the channel comes from the job:
    vendor email, staffing vendor or direct employer), the split in force, and a suggestion that
    changes nothing until approved."""
    return await service.channels(request.app.state.pool, who)


@router.post("/plan", operation_id="approveChannelPlan", status_code=201)
async def approve_plan(
    body: PlanIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> PlanOut:
    """Save a split the person approved; earlier ones stay in the history."""
    return await service.approve(request.app.state.pool, who, body)

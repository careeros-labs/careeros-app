"""Bridge work: /api/v1/bridge-work."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.bridge_work import service
from careeros_api.bridge_work.schemas import BridgeWorkOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/bridge-work",
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)


@router.get("", operation_id="getBridgeWork")
async def get_bridge_work(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> BridgeWorkOut:
    """Short paid work while you look: open contract, temporary or part-time jobs already in
    CareerOS that pass every gate (your work types, workplace, places, pay and work status; no
    warning signs). Unknown never passes. Nothing is fetched."""
    return await service.bridge_work(request.app.state.pool, request.app.state.kek, who)

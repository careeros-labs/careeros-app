"""The submittal (bench) card: /api/v1/me/bench-card."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.bench import service, shares
from careeros_api.bench.schemas import BenchCardOut, ShareIn, ShareListOut, ShareOut
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/me/bench-card",
    tags=["profile"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)


@router.get("", operation_id="getBenchCard")
async def get_bench_card(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> BenchCardOut:
    """What a vendor needs to submit you, from your own records: no SSN, birth date, visa number
    or ID. Nothing is sent; you print, copy or save it yourself."""
    return await service.bench_card(request.app.state.pool, request.app.state.kek, who)


@router.get("/shares", operation_id="listCardShares")
async def list_shares(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> ShareListOut:
    """Who you gave your card to, newest first, and whether a "still looking?" answer is due."""
    return await shares.shares(request.app.state.pool, who)


@router.post("/shares", operation_id="shareCard", status_code=201)
async def share_card(
    body: ShareIn, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> ShareOut:
    """Record that you are copying, printing or saving your card for this vendor (a consent row).
    Nothing is sent. 409 still_looking after 14 quiet days."""
    return await shares.share(request.app.state.pool, who, body)


@router.post("/shares/still-looking", operation_id="stillLooking", status_code=201)
async def still_looking(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> ShareListOut:
    """You are still looking: sharing your card is open again for 14 days."""
    return await shares.still_looking(request.app.state.pool, who)


@router.post("/shares/{share_id}/withdraw", operation_id="withdrawCardShare")
async def withdraw_share(
    share_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> ShareOut:
    """Withdraw your OK for this vendor to use your card. The record stays, marked withdrawn."""
    return await shares.withdraw(request.app.state.pool, who, share_id)

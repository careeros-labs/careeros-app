from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.versions import required_version
from careeros_api.referrals import service
from careeros_api.referrals.schemas import (
    ReferralIn,
    ReferralListOut,
    ReferralOut,
    ReferralUpdateIn,
    RepeatCheckOut,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["referrals"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]
IfMatch = Annotated[
    str, Header(max_length=20, description='The ETag you loaded, e.g. "3"; an older one gives 409')
]


@router.post("/contacts/{contact_id}/referrals", operation_id="createReferral", status_code=201)
async def create_referral(
    contact_id: UUID, body: ReferralIn, request: Request, response: Response, who: Writer
) -> ReferralOut:
    """The user asked this contact for a referral to an application or a company. Nothing is
    sent: the user asks them in their own words."""
    state = request.app.state
    made = await service.ask(state.pool, state.kek, who, contact_id, body)
    response.headers["ETag"] = f'"{made.version}"'
    return made


@router.get("/contacts/{contact_id}/referral-check", operation_id="checkReferralRepeat")
async def check_referral_repeat(
    contact_id: UUID, request: Request, who: Reader, on: date | None = None
) -> RepeatCheckOut:
    """Warns before asking the same person twice in 30 days (on defaults to today). The ask is
    still allowed; the user decides."""
    return await service.repeat_check(request.app.state.pool, who, contact_id, on)


@router.get("/referrals", operation_id="listReferrals")
async def list_referrals(
    request: Request, who: Reader, contact_id: UUID | None = None, open: bool = False
) -> ReferralListOut:
    """Newest ask first (at most 200). contact_id: one contact's asks (404 when not here).
    open=true: waiting for an answer (asked, agreed) or a thank-you still to send."""
    state = request.app.state
    return await service.referrals(state.pool, state.kek, who, contact_id, open)


@router.patch("/referrals/{referral_id}", operation_id="updateReferral")
async def update_referral(
    referral_id: UUID,
    body: ReferralUpdateIn,
    request: Request,
    response: Response,
    who: Writer,
    if_match: IfMatch,
) -> ReferralOut:
    """Only the fields sent change. thanked true stamps the thank-you as sent."""
    state = request.app.state
    changed = await service.change(
        state.pool, state.kek, who, referral_id, required_version(if_match), body
    )
    response.headers["ETag"] = f'"{changed.version}"'
    return changed

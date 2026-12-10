"""RTR scope check before signing, and the vendor's submission receipt after."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.rtr import scope
from careeros_api.rtr.scope_schemas import (
    RtrScopeCheckIn,
    RtrScopeCheckOut,
    RtrScopeConfirmIn,
    RtrScopeOut,
)

router = APIRouter(
    prefix="/api/v1/rtr",
    tags=["rtr"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.post("/scope-check", operation_id="checkRtrScope")
async def check_scope(body: RtrScopeCheckIn, who: Reader) -> RtrScopeCheckOut:
    """Before signing: is the pasted RTR open-ended, and narrower wording to ask for. Code only,
    no AI; nothing is stored."""
    return scope.check(body)


@router.get("/{rtr_id}/scope", operation_id="getRtrScope")
async def get_scope(rtr_id: UUID, request: Request, who: Reader) -> RtrScopeOut:
    """The saved RTR's scope check, a reply asking the vendor to confirm the submission, and
    whether it did, with this vendor's "2 of 5 confirmed"."""
    return await scope.get_scope(request.app.state.pool, request.app.state.kek, who, rtr_id)


@router.put("/{rtr_id}/confirmation", operation_id="confirmRtrSubmission")
async def confirm(
    rtr_id: UUID, body: RtrScopeConfirmIn, request: Request, who: Writer
) -> RtrScopeOut:
    """The vendor confirmed it submitted you. Again keeps the first date."""
    return await scope.confirm(
        request.app.state.pool, request.app.state.kek, who, rtr_id, body.mail_message_id
    )


@router.delete("/{rtr_id}/confirmation", operation_id="unconfirmRtrSubmission")
async def unconfirm(rtr_id: UUID, request: Request, who: Writer) -> RtrScopeOut:
    """Back to waiting."""
    return await scope.unconfirm(request.app.state.pool, request.app.state.kek, who, rtr_id)

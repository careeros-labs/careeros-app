from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.fill_map import service
from careeros_api.fill_map.schemas import (
    FillMapAts,
    FillMapConfirmIn,
    FillMapOut,
    FillMapSharingIn,
    FillMapSharingOut,
    FillSwitchesIn,
    FillSwitchesOut,
)
from careeros_api.identity import Principal
from careeros_api.identity.router import (
    signed_in,
    signed_in_or_token,
    signed_in_write,
    signed_in_write_or_token,
)

router = APIRouter(prefix="/api/v1/fill/question-map", tags=["fill"])
Filler = Annotated[Principal, Depends(signed_in_or_token("fill:read"))]
FillerPost = Annotated[Principal, Depends(signed_in_write_or_token("fill:read"))]
# The sharing switch is the person's own choice: their session only, never the extension's token.
Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("/sharing", operation_id="getFillSharing")
async def get_sharing(request: Request, who: Reader) -> FillMapSharingOut:
    """ "Help others fill forms": on unless turned off; the disclosure to show next to it."""
    return await service.sharing(request.app.state.pool, who)


@router.put("/sharing", operation_id="setFillSharing")
async def set_sharing(body: FillMapSharingIn, request: Request, who: Writer) -> FillMapSharingOut:
    """Off: your confirmations are never counted for others (they still help you)."""
    return await service.set_sharing(request.app.state.pool, who, body.share)


@router.get("", operation_id="getFillQuestionMap")
async def get_question_map(ats: FillMapAts, request: Request, who: Filler) -> FillMapOut:
    """CO-APP-14: your confirmed questions on this ATS, and those 10 or more people confirmed.
    Keys only, never answers. Session, or `Authorization: Bearer` with scope fill:read."""
    return await service.question_map(request.app.state.pool, who, ats)


@router.put("", operation_id="confirmFillQuestion", status_code=204)
async def confirm_question(body: FillMapConfirmIn, request: Request, who: FillerPost) -> Response:
    """This form question takes this answer key; yours replaces any earlier one."""
    await service.confirm(request.app.state.pool, who, body)
    return Response(status_code=204)


@router.get("/switches", operation_id="getFillSwitches")
async def get_switches(request: Request, who: Filler) -> FillSwitchesOut:
    """CO-PROF-07: per profile field, fill / ask / never. The extension reads it before filling."""
    return await service.switches(request.app.state.pool, who)


@router.put("/switches", operation_id="setFillSwitches")
async def set_switches(body: FillSwitchesIn, request: Request, who: FillerPost) -> FillSwitchesOut:
    """Set from web Settings or the extension's Fill settings: one list, two places to change it."""
    return await service.set_switches(request.app.state.pool, who, body.switches)

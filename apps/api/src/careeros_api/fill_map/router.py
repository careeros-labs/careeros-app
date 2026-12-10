from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.fill_map import service
from careeros_api.fill_map.schemas import FillMapAts, FillMapConfirmIn, FillMapOut
from careeros_api.identity import Principal
from careeros_api.identity.router import signed_in_or_token, signed_in_write_or_token

router = APIRouter(prefix="/api/v1/fill/question-map", tags=["fill"])
Filler = Annotated[Principal, Depends(signed_in_or_token("fill:read"))]
FillerPost = Annotated[Principal, Depends(signed_in_write_or_token("fill:read"))]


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

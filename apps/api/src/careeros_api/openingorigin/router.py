from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.openingorigin import service
from careeros_api.openingorigin.schemas import OpeningOriginOut
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)


@router.get("/api/v1/jobs/{job_id}/likely-first-copy", operation_id="getLikelyFirstCopy")
async def get_likely_first_copy(
    job_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> OpeningOriginOut:
    """Of the vendor copies of this job's opening, the one likely closest to the client (a guess
    from arrival time, the text other copies repeat and the highest rate per tax term), with plain
    reasons. Rules only, no AI; null when the signals disagree or are too weak."""
    return await service.likely_first_copy(
        request.app.state.pool, request.app.state.kek, who, job_id
    )

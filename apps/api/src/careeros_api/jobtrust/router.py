from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.jobtrust import service
from careeros_api.jobtrust.schemas import TrustScoreOut
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)


@router.get("/api/v1/jobs/{job_id}/trust", operation_id="getJobTrust")
async def get_job_trust(
    job_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> TrustScoreOut:
    """A 0-100 trust score for this job and, for a job from your mail, its sender. Every input
    shows its value, source and effect; an input we do not have says "not known" and adds
    nothing. Rules only, no network call; a hint to check, never a verdict."""
    return await service.job_trust(request.app.state.pool, who, job_id)

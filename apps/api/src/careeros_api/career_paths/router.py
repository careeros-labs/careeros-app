"""Career paths: /api/v1/career-paths."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.career_paths import service
from careeros_api.career_paths.schemas import CareerPathsOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/career-paths",
    tags=["insights"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}},
)


@router.get("", operation_id="getCareerPaths")
async def get_career_paths(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> CareerPathsOut:
    """Backend, data or applied AI: how many of your confirmed stories and open tracked jobs use
    each path's words, and the path both point to. A suggestion from counts, not career advice."""
    return await service.career_paths(request.app.state.pool, request.app.state.kek, who)

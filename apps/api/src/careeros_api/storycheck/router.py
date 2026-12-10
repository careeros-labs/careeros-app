"""Same-story check: /api/v1/applications/{application_id}/story-check."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.storycheck import service
from careeros_api.storycheck.schemas import StoryCheckOut

router = APIRouter(
    prefix="/api/v1/applications/{application_id}/story-check",
    tags=["story-check"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)

Reader = Annotated[Principal, Depends(signed_in)]


@router.get("", operation_id="getStoryCheck")
async def get_story_check(application_id: UUID, request: Request, who: Reader) -> StoryCheckOut:
    """Do the vendor's mail, the RTR, the offer and the contract say the same rate, tax term,
    end client, length and start? Only stated values; a warning, never a block."""
    return await service.story_check(
        request.app.state.pool, request.app.state.kek, who, application_id
    )

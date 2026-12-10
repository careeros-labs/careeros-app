"""What changed in the posting since applying:
/api/v1/applications/{application_id}/posting-changes."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from careeros_api.editwatch import service
from careeros_api.editwatch.schemas import PostingChangesOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/applications/{application_id}/posting-changes",
    tags=["applications"],
    responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)


@router.get("", operation_id="getPostingChanges")
async def posting_changes(
    application_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> PostingChangesOut:
    """Pay, workplace, tax terms and open/closed: the posting copy from applying against the job
    now, each change with both sentences. has_copy is false when no copy was kept then."""
    return await service.changes_since_applying(request.app.state.pool, who, application_id)

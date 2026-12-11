from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from careeros_api.activity import feed
from careeros_api.activity.schemas import ActivityFeedOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(prefix="/api/v1", tags=["activity"], responses={401: {"model": ErrorOut}})


@router.get("/activity", operation_id="listActivity")
async def list_activity(
    request: Request,
    who: Annotated[Principal, Depends(signed_in)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> ActivityFeedOut:
    """What CareerOS did on its own, newest first: application stages moved from a mail, and jobs
    Autopilot prepared or skipped for safety, each with a link to the proof and whether it can be
    undone. What the person did themself is not listed. Only this person's own data."""
    return await feed.feed(request.app.state.pool, who, limit)

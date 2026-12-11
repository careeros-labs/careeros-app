from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from careeros_api.activity import decisions, feed
from careeros_api.activity.schemas import ActivityFeedOut, DecisionOut
from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut, NotFoundError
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


@router.get(
    "/activity/{decision_id}/why",
    operation_id="getDecisionWhy",
    responses={404: {"model": ErrorOut}},
)
async def get_decision_why(
    request: Request, who: Annotated[Principal, Depends(signed_in)], decision_id: UUID
) -> DecisionOut:
    """Why CareerOS decided something on its own (the decision_id of an activity item): the
    words, one line per rule it looked at, and the rules version. Only this person's own."""
    found = await decisions.why(request.app.state.pool, who, decision_id)
    if found is None:
        raise NotFoundError()
    return found

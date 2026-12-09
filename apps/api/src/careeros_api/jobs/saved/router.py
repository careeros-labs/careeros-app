from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ValidationError

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.jobs.saved import alerts, service
from careeros_api.jobs.saved.schemas import SavedSearchIn, SavedSearchOut, SavedSearchPatch
from careeros_api.platform.errors import COUNTED, ErrorOut

router = APIRouter(
    prefix="/api/v1",
    tags=["saved-searches"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        409: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("/saved-searches", operation_id="listSavedSearches", responses=COUNTED)
async def list_saved_searches(request: Request, who: Reader) -> list[SavedSearchOut]:
    return await service.list_searches(request.app.state.pool, who)


@router.post(
    "/saved-searches", operation_id="createSavedSearch", status_code=201, responses=COUNTED
)
async def create_saved_search(body: SavedSearchIn, request: Request, who: Writer) -> SavedSearchOut:
    """409 alert_cap_reached past 20 alerts; 409 fast_lane_taken when another search has it."""
    return await service.create_search(request.app.state.pool, who, body)


@router.patch("/saved-searches/{search_id}", operation_id="updateSavedSearch", responses=COUNTED)
async def update_saved_search(
    search_id: UUID, body: SavedSearchPatch, request: Request, who: Writer
) -> SavedSearchOut:
    return await service.update_search(request.app.state.pool, who, search_id, body)


@router.delete(
    "/saved-searches/{search_id}",
    operation_id="deleteSavedSearch",
    status_code=204,
    responses=COUNTED,
)
async def delete_saved_search(search_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete_search(request.app.state.pool, who, search_id)
    return Response(status_code=204)


class UnsubscribeIn(BaseModel):
    token: str


@router.post(
    "/notifications/unsubscribe",
    operation_id="unsubscribeFromAlerts",
    status_code=204,
    tags=["notifications"],
    openapi_extra={
        "requestBody": {
            "required": False,
            "content": {"application/json": {"schema": UnsubscribeIn.model_json_schema()}},
        }
    },
)
async def unsubscribe_from_alerts(
    request: Request, token: Annotated[str | None, Query(max_length=100)] = None
) -> Response:
    """Turns off all alerts, without signing in. A mail program sends the token in the address
    and the body "List-Unsubscribe=One-Click" (RFC 8058); the unsubscribe page sends {"token"}.
    Always 204, so the answer never tells whether a token was real. There is no GET: link
    checkers open links, and opening one must never unsubscribe anybody."""
    small = int(request.headers.get("content-length") or 0) <= 1000
    if (
        token is None
        and small
        and request.headers.get("content-type", "").startswith("application/json")
    ):
        try:
            token = UnsubscribeIn.model_validate_json(await request.body()).token
        except ValidationError:
            token = None
    if token and len(token) <= 100:
        await alerts.unsubscribe(request.app.state.pool, token)
    return Response(status_code=204)

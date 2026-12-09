from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.jobs.saved import service
from careeros_api.jobs.saved.schemas import SavedSearchIn, SavedSearchOut, SavedSearchPatch
from careeros_api.platform.errors import ErrorOut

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


@router.get("/saved-searches", operation_id="listSavedSearches")
async def list_saved_searches(request: Request, who: Reader) -> list[SavedSearchOut]:
    return await service.list_searches(request.app.state.pool, who)


@router.post("/saved-searches", operation_id="createSavedSearch", status_code=201)
async def create_saved_search(body: SavedSearchIn, request: Request, who: Writer) -> SavedSearchOut:
    """409 alert_cap_reached past 20 alerts; 409 fast_lane_taken when another search has it."""
    return await service.create_search(request.app.state.pool, who, body)


@router.patch("/saved-searches/{search_id}", operation_id="updateSavedSearch")
async def update_saved_search(
    search_id: UUID, body: SavedSearchPatch, request: Request, who: Writer
) -> SavedSearchOut:
    return await service.update_search(request.app.state.pool, who, search_id, body)


@router.delete("/saved-searches/{search_id}", operation_id="deleteSavedSearch", status_code=204)
async def delete_saved_search(search_id: UUID, request: Request, who: Writer) -> Response:
    await service.delete_search(request.app.state.pool, who, search_id)
    return Response(status_code=204)

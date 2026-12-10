from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.watches import service
from careeros_api.watches.schemas import WatchIn, WatchListOut, WatchOut

router = APIRouter(
    prefix="/api/v1/watches",
    tags=["watches"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)

Reader = Annotated[Principal, Depends(signed_in)]
Writer = Annotated[Principal, Depends(signed_in_write)]


@router.get("", operation_id="listWatches")
async def list_watches(request: Request, who: Reader) -> WatchListOut:
    """Companies and skills you watch, oldest first."""
    return await service.list_watches(request.app.state.pool, who)


@router.post("", operation_id="createWatch", status_code=201)
async def create_watch(
    request: Request, response: Response, body: WatchIn, who: Writer
) -> WatchOut:
    """201 new; 200 with the existing watch when this name (any case) is already watched. At most
    50 watches (422 validation_failed)."""
    watch, created = await service.add(request.app.state.pool, who, body)
    if not created:
        response.status_code = 200
    return watch


@router.delete("/{watch_id}", operation_id="deleteWatch", status_code=204)
async def delete_watch(request: Request, who: Writer, watch_id: UUID) -> None:
    """Stop watching. Another person's watch is 404."""
    await service.remove(request.app.state.pool, who, watch_id)

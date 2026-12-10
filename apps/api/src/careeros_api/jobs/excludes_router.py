"""The saved exclude list: /api/v1/search-excludes."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.jobs import excludes
from careeros_api.jobs.excludes import ExcludeIn, ExcludeListOut, ExcludeOut
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/search-excludes",
    tags=["jobs"],
    responses={
        401: {"model": ErrorOut},
        403: {"model": ErrorOut},
        404: {"model": ErrorOut},
        422: {"model": ErrorOut},
    },
)


@router.get("", operation_id="listSearchExcludes")
async def list_excludes(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> ExcludeListOut:
    """Companies and words you never want to see in search."""
    return await excludes.list_excludes(request.app.state.pool, who)


@router.post("", operation_id="addSearchExclude", status_code=201)
async def add_exclude(
    body: ExcludeIn,
    request: Request,
    response: Response,
    who: Annotated[Principal, Depends(signed_in_write)],
) -> ExcludeOut:
    """201 new, 200 when the same company or word (any capitals) is already on your list."""
    made, new = await excludes.add(request.app.state.pool, who, body)
    response.status_code = 201 if new else 200
    return made


@router.delete("/{exclude_id}", operation_id="deleteSearchExclude", status_code=204)
async def delete_exclude(
    exclude_id: UUID, request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Response:
    await excludes.delete(request.app.state.pool, who, exclude_id)
    return Response(status_code=204)

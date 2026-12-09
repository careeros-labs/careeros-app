from typing import Annotated

from fastapi import APIRouter, Depends, Request

from careeros_api.identity import Principal, signed_in
from careeros_api.platform.errors import ErrorOut
from careeros_api.sources import service
from careeros_api.sources.schemas import SourceHealth

router = APIRouter(prefix="/api/v1/sources", tags=["sources"], responses={401: {"model": ErrorOut}})


@router.get("/health", operation_id="listSources")
async def list_sources(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> list[SourceHealth]:
    """Every public job board we read and how healthy it is: ok, then failing, then paused,
    by company. Boards are added by the team, not here."""
    return await service.source_health(request.app.state.pool, who)

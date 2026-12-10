from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform import limits
from careeros_api.platform.errors import ErrorOut
from careeros_api.sources import service
from careeros_api.sources.schemas import (
    DismissIn,
    SourceHealth,
    SourceIn,
    SourcesSummary,
    SourceSuggestion,
    SourceUpdateIn,
    SystemHealth,
)

router = APIRouter(prefix="/api/v1/sources", tags=["sources"], responses={401: {"model": ErrorOut}})
# Team only (users.role = admin). Anyone else gets 404, as if these pages did not exist.
admin_router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}},
)
CHECKS_PER_MINUTE = 1  # per board: one read at a time is plenty, and kind to the site


@router.get("/health", operation_id="listSources")
async def list_sources(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> list[SourceHealth]:
    """Every public job board we read and how healthy it is: ok, then failing, then paused,
    by company. Admins change boards through /api/v1/admin/sources."""
    return await service.source_health(request.app.state.pool, who)


@router.get("/summary", operation_id="getSourcesSummary")
async def get_sources_summary(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> SourcesSummary:
    """How far reading the job boards has got, in a few counts: cheap enough to ask again every
    few seconds while `collecting` is true, so the Jobs page can say "still collecting jobs"."""
    return await service.sources_summary(request.app.state.pool, who)


async def _admin_reader(
    request: Request, who: Annotated[Principal, Depends(signed_in)]
) -> Principal:
    await service.require_admin(request.app.state.pool, who)
    return who


async def _admin_writer(
    request: Request, who: Annotated[Principal, Depends(signed_in_write)]
) -> Principal:
    await service.require_admin(request.app.state.pool, who)
    return who


AdminReader = Annotated[Principal, Depends(_admin_reader)]
AdminWriter = Annotated[Principal, Depends(_admin_writer)]


@admin_router.post(
    "/sources",
    operation_id="addSource",
    status_code=201,
    responses={422: {"model": ErrorOut}},
)
async def add_source(
    body: SourceIn, request: Request, response: Response, who: AdminWriter
) -> SourceHealth:
    """Adds a job board by its link; the reader (Greenhouse, Lever, ...) comes from the link.
    201 new, 200 when we already have it (left as it is). 422 for a site we cannot read."""
    source, created = await service.add_source(request.app.state.pool, who, body)
    response.status_code = 201 if created else 200
    return source


@admin_router.get("/sources/suggestions", operation_id="listSourceSuggestions")
async def list_source_suggestions(request: Request, who: AdminReader) -> list[SourceSuggestion]:
    """Boards we do not read yet that public jobs' links point at; people's saves add to the
    count only when 10 or more other people saved there, give or take 2 of noise (the same each
    time). Nothing is fetched; add one with addSource."""
    return await service.suggest_sources(request.app.state.pool, who, request.app.state.secret)


@admin_router.post(
    "/sources/suggestions/dismiss",
    operation_id="dismissSourceSuggestion",
    status_code=204,
    responses={422: {"model": ErrorOut}},
)
async def dismiss_source_suggestion(body: DismissIn, request: Request, who: AdminWriter) -> None:
    """Hides a suggested board for the whole team. 422 for a link that names no board."""
    await service.dismiss_suggestion(request.app.state.pool, who, body.url)


@admin_router.patch("/sources/{source_id}", operation_id="updateSource")
async def update_source(
    source_id: UUID, body: SourceUpdateIn, request: Request, who: AdminWriter
) -> SourceHealth:
    """Pause, resume (read again now) or change how often (tier) a board is read."""
    return await service.update_source(request.app.state.pool, who, source_id, body)


@admin_router.post(
    "/sources/{source_id}/check",
    operation_id="checkSource",
    status_code=202,
    responses={409: {"model": ErrorOut}},
)
async def check_source(source_id: UUID, request: Request, who: AdminWriter) -> SourceHealth:
    """Reads the board once, within seconds; also retries a failing board. Follow its
    last_checked_at in listSources. 429 when checked in the last minute, or while the site
    itself asked us to wait (Retry-After); 409 board_paused."""
    await limits.enforce(request, "source_check", str(source_id), CHECKS_PER_MINUTE, limits.MINUTE)
    return await service.check_source(request.app.state.pool, who, source_id)


@admin_router.get("/health", operation_id="getSystemHealth")
async def system_health(request: Request, who: AdminReader) -> SystemHealth:
    """Is the background work alive: worker and scheduler heartbeats, waiting and failed tasks."""
    return await service.system_health(request.app.state.pool, who)

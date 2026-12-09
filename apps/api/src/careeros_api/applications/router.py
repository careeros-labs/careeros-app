from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from careeros_api.applications import service
from careeros_api.applications.schemas import (
    ApplicationCreateIn,
    ApplicationListOut,
    ApplicationOut,
    ApplicationStage,
    ApplicationUpdateIn,
)
from careeros_api.identity import Principal, signed_in, signed_in_write
from careeros_api.platform.errors import ErrorOut
from careeros_api.platform.pagination import DEFAULT_LIMIT, MAX_LIMIT

router = APIRouter(
    prefix="/api/v1/applications",
    tags=["applications"],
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


@router.post("", operation_id="createApplication", status_code=201)
async def create_application(
    body: ApplicationCreateIn, request: Request, response: Response, who: Writer
) -> ApplicationOut:
    """201 for a new application; 200 when this job was already saved (one per job)."""
    application, created = await service.save_job(request.app.state.pool, who, body.job_id)
    response.status_code = 201 if created else 200
    return application


@router.get("", operation_id="listApplications")
async def list_applications(
    request: Request,
    who: Reader,
    stage: Annotated[list[ApplicationStage] | None, Query(max_length=12)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> ApplicationListOut:
    return await service.list_applications(
        request.app.state.pool, who, tuple(stage or ()), cursor, limit
    )


@router.get("/{application_id}", operation_id="getApplication")
async def get_application(request: Request, who: Reader, application_id: UUID) -> ApplicationOut:
    return await service.get(request.app.state.pool, who, application_id)


@router.patch("/{application_id}", operation_id="updateApplication")
async def update_application(
    application_id: UUID,
    body: ApplicationUpdateIn,
    request: Request,
    who: Writer,
    if_match: Annotated[int, Header(description="The version you loaded; an older one gives 409")],
) -> ApplicationOut:
    return await service.move(request.app.state.pool, who, application_id, if_match, body.stage)

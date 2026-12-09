from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal, signed_in
from careeros_api.jobs import service
from careeros_api.jobs.repo import JobFilters
from careeros_api.jobs.schemas import (
    EmploymentType,
    JobDetail,
    JobSearchOut,
    PostedWithin,
    TaxTerm,
    Workplace,
)
from careeros_api.platform.errors import ErrorOut

router = APIRouter(
    prefix="/api/v1/jobs",
    tags=["jobs"],
    responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}, 422: {"model": ErrorOut}},
)

SignedIn = Annotated[Principal, Depends(signed_in)]


def _pool(request: Request) -> AsyncConnectionPool:
    pool: AsyncConnectionPool = request.app.state.pool
    return pool


@router.get("/search", operation_id="searchJobs")
async def search_jobs(
    request: Request,
    who: SignedIn,
    q: Annotated[str | None, Query(max_length=200)] = None,
    location: Annotated[str | None, Query(max_length=100)] = None,
    workplace: Annotated[list[Workplace] | None, Query(max_length=3)] = None,
    employment_type: Annotated[list[EmploymentType] | None, Query(max_length=6)] = None,
    tax_terms: Annotated[list[TaxTerm] | None, Query(max_length=6)] = None,
    posted_within: Annotated[PostedWithin | None, Query(description="days")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(max_length=300)] = None,
) -> JobSearchOut:
    filters = JobFilters(
        q=q.strip() or None if q else None,
        location=location.strip() or None if location else None,
        workplace=tuple(workplace or ()),
        employment_type=tuple(employment_type or ()),
        tax_terms=tuple(tax_terms or ()),
        posted_within_days=int(posted_within) if posted_within else None,
    )
    return await service.search(_pool(request), who, filters, cursor, limit)


@router.get("/{job_id}", operation_id="getJob")
async def get_job(request: Request, who: SignedIn, job_id: UUID) -> JobDetail:
    return await service.get(_pool(request), who, job_id)

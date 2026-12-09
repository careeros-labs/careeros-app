"""The tracker: save a job, list applications, move one to another stage."""

from typing import Any, get_args
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo
from careeros_api.applications.schemas import (
    ApplicationJobOut,
    ApplicationListOut,
    ApplicationOut,
    JobWorkplace,
    MyApplication,
)
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConflictError, NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor


async def save_job(
    pool: AsyncConnectionPool, who: Principal, job_id: UUID
) -> tuple[ApplicationOut, bool]:
    """Returns the application and whether it is new. Saving a job twice gives the same one."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.job_is_visible(conn, job_id):
            raise NotFoundError
        application_id, created = await repo.create(conn, who.workspace_id, who.user_id, job_id)
        return await _load(conn, who.workspace_id, application_id), created


async def get(pool: AsyncConnectionPool, who: Principal, application_id: UUID) -> ApplicationOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await _load(conn, who.workspace_id, application_id)


async def list_applications(
    pool: AsyncConnectionPool,
    who: Principal,
    stages: tuple[str, ...],
    cursor: str | None,
    limit: int,
) -> ApplicationListOut:
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(conn, who.workspace_id, stages, after, limit + 1)
    page = rows[:limit]
    last = page[-1] if page and len(rows) > limit else None
    return ApplicationListOut(
        items=[_out(row) for row in page],
        next_cursor=write_cursor(last["stage_changed_at"], last["id"]) if last else None,
    )


async def move(
    pool: AsyncConnectionPool, who: Principal, application_id: UUID, version: int, stage: str
) -> ApplicationOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        result = await repo.change_stage(conn, who.workspace_id, application_id, version, stage)
        if result == "missing":
            raise NotFoundError
        if result == "stale":
            raise ConflictError
        return await _load(conn, who.workspace_id, application_id)


async def my_applications(
    conn: AsyncConnection, workspace_id: UUID, job_ids: list[UUID]
) -> dict[UUID, MyApplication]:
    """For job cards: which of these jobs the workspace has saved or applied to."""
    found = await repo.stages_for_jobs(conn, workspace_id, job_ids)
    return {
        job: MyApplication.model_validate({"id": app, "stage": stage})
        for job, (app, stage) in found.items()
    }


async def _load(conn: AsyncConnection, workspace_id: UUID, application_id: UUID) -> ApplicationOut:
    row = await repo.get(conn, workspace_id, application_id)
    if row is None:
        raise NotFoundError
    return _out(row)


def _out(row: dict[str, Any]) -> ApplicationOut:
    return ApplicationOut(
        id=row["id"],
        stage=row["stage"],
        stage_changed_at=row["stage_changed_at"],
        applied_at=row["applied_at"],
        created_at=row["created_at"],
        version=row["version"],
        job=ApplicationJobOut(
            id=row["job_id"],
            title=row["job_title"],
            company_name=row["company_name"],
            workplace=_workplace(row["job_workplace"]),
        ),
    )


_WORKPLACES: dict[str | None, JobWorkplace] = {w: w for w in get_args(JobWorkplace)}


def _workplace(value: str | None) -> JobWorkplace | None:
    return _WORKPLACES.get(value)  # stored "unknown" becomes null

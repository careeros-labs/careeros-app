"""The tracker: save a job, list applications, move one to another stage."""

import csv
import io
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo
from careeros_api.applications.schemas import (
    MAX_TAGS,
    ApplicationJobOut,
    ApplicationListOut,
    ApplicationOut,
    ApplicationViewIn,
    ApplicationViewOut,
    BulkResult,
    BulkUpdateIn,
    JobWorkplace,
    ListFilters,
    MyApplication,
)
from careeros_api.identity import Principal
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConflictError, NotFoundError, ViewCapReachedError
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
    filters: ListFilters,
    cursor: str | None,
    limit: int,
) -> ApplicationListOut:
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_page(conn, who.workspace_id, filters, after, limit + 1)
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


async def bulk_update(
    pool: AsyncConnectionPool, who: Principal, body: BulkUpdateIn
) -> list[BulkResult]:
    """Each row on its own terms: its version is checked, and one row's conflict never stops the
    others. The rows that changed are saved together."""
    results: dict[int, BulkResult] = {}
    # Rows are locked in id order, so two bulk changes at once never wait on each other in a loop.
    order = sorted(range(len(body.items)), key=lambda i: body.items[i].id)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        for index in order:
            item = body.items[index]
            if body.stage is not None:
                result = await repo.change_stage(
                    conn, who.workspace_id, item.id, item.version, body.stage
                )
            else:
                result = await _change_marks(conn, who.workspace_id, item.id, item.version, body)
            outcome = _OUTCOMES[result]
            row = None
            if outcome in ("changed", "unchanged"):
                row = await repo.get(conn, who.workspace_id, item.id)
            results[index] = BulkResult(
                id=item.id, outcome=outcome, application=_out(row) if row else None
            )
    return [results[i] for i in range(len(body.items))]


_OUTCOMES: dict[str, Any] = {
    "changed": "changed",
    "same": "unchanged",
    "stale": "conflict",
    "missing": "not_found",
    "full": "too_many_tags",
}


async def _change_marks(
    conn: AsyncConnection,
    workspace_id: UUID,
    application_id: UUID,
    version: int,
    body: BulkUpdateIn,
) -> str:
    found = await repo.lock_marks(conn, workspace_id, application_id)
    if found is None:
        return "missing"
    tags, archived_at, current = found
    if current != version:
        return "stale"
    new_tags, new_archived = marks_after(body, tags, archived_at, datetime.now(UTC))
    if len(new_tags) > MAX_TAGS:
        return "full"
    if new_tags == tags and new_archived == archived_at:
        return "same"
    await repo.set_marks(conn, workspace_id, application_id, new_tags, new_archived)
    return "changed"


def marks_after(
    body: BulkUpdateIn, tags: list[str], archived_at: datetime | None, now: datetime
) -> tuple[list[str], datetime | None]:
    """Tags and archive time after the action. Archiving keeps the first archive time."""
    match body.action:
        case "add_tag" if body.tag is not None and body.tag not in tags:
            return [*tags, body.tag], archived_at
        case "remove_tag":
            return [t for t in tags if t != body.tag], archived_at
        case "archive":
            return tags, archived_at or now
        case "unarchive":
            return tags, None
    return tags, archived_at


MAX_VIEWS = 30


async def list_views(pool: AsyncConnectionPool, who: Principal) -> list[ApplicationViewOut]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_views(conn, who.workspace_id, who.user_id)
    return [ApplicationViewOut.model_validate(row) for row in rows]


async def save_view(
    pool: AsyncConnectionPool, who: Principal, body: ApplicationViewIn
) -> tuple[ApplicationViewOut, bool]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # Two saves at once could both pass this count; the cap only stops runaway growth.
        names = {v["name"] for v in await repo.list_views(conn, who.workspace_id, who.user_id)}
        if len(names) >= MAX_VIEWS and body.name not in names:
            raise ViewCapReachedError
        row, created = await repo.save_view(
            conn, who.workspace_id, who.user_id, body.name, body.settings.model_dump()
        )
    return ApplicationViewOut.model_validate(row), created


async def delete_view(pool: AsyncConnectionPool, who: Principal, view_id: UUID) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.delete_view(conn, who.workspace_id, who.user_id, view_id):
            raise NotFoundError


CSV_HEADER = (
    "Job title",
    "Company",
    "Stage",
    "Saved at (UTC)",
    "Applied at (UTC)",
    "Last change (UTC)",
    "Workplace",
    "Pay",
    "Tax terms",
    "Job link",
    "Apply link",
)
# Excel runs a cell that starts with one of these as a formula, even in a CSV file.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


async def export_csv(pool: AsyncConnectionPool, who: Principal) -> str:
    """Every application of the workspace as CSV text for Excel: a BOM first, CRLF line ends."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.export_rows(conn, who.workspace_id)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for row in found:
        writer.writerow(
            _cell(value)
            for value in (
                row["job_title"],
                row["company_name"],
                row["stage"].replace("_", " ").capitalize(),
                _when(row["created_at"]),
                _when(row["applied_at"]),
                _when(row["stage_changed_at"]),
                _workplace(row["job_workplace"]),
                _pay_text(row["job_pay"]),
                ", ".join(row["job_tax_terms"]) if isinstance(row["job_tax_terms"], list) else "",
                row["job_url"],
                row["job_apply_url"],
            )
        )
    return "\ufeff" + out.getvalue()


def _cell(value: str | None) -> str:
    text = value or ""
    return "'" + text if text.startswith(_FORMULA_START) else text


def _when(at: datetime | None) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%d %H:%M") if at else ""


def _pay_text(pay: Any) -> str:
    """70-85 USD/hour; 70+ when only a minimum is known, up to 85 when only a maximum."""
    if not isinstance(pay, dict):
        return ""
    low, high = pay.get("min"), pay.get("max")
    if low and high:
        text = str(low) if low == high else f"{low}-{high}"
    elif low or high:
        text = f"{low}+" if low else f"up to {high}"
    else:
        return ""
    currency, period = pay.get("currency"), pay.get("period")
    if currency and currency != "unknown":
        text += f" {currency}"
    if period and period != "unknown":
        text += f"/{period}"
    return text


async def my_applications(
    conn: AsyncConnection, workspace_id: UUID, job_ids: list[UUID]
) -> dict[UUID, MyApplication]:
    """For job cards: which of these jobs the workspace has saved or applied to."""
    found = await repo.stages_for_jobs(conn, workspace_id, job_ids)
    return {
        job: MyApplication.model_validate({"id": app, "stage": stage})
        for job, (app, stage) in found.items()
    }


async def application_owner(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID
) -> UUID | None:
    """For modules that hang rows on an application: its owner, or None when it is not here."""
    return await repo.owner(conn, workspace_id, application_id)


async def jobs_of(
    conn: AsyncConnection, workspace_id: UUID, application_ids: list[UUID]
) -> dict[UUID, ApplicationJobOut]:
    """application id → its job (title, company, workplace), for lists of things on applications."""
    rows = await repo.get_many(conn, workspace_id, application_ids)
    return {row["id"]: _out(row).job for row in rows}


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
        tags=row["tags"],
        archived_at=row["archived_at"],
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

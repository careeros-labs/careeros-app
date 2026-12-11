"""Weekly timesheets per contract. A submitted week that waits more than 3 working days (Monday to
Friday; public holidays are not known yet) for approval is flagged. "Today" is the UTC date."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection, errors, sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.offers import rates
from careeros_api.offers import repo as offers
from careeros_api.offers.timesheet_schemas import (
    TimesheetIn,
    TimesheetListOut,
    TimesheetOut,
    TimesheetPatch,
)
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.versions import check_version

WAIT_DAYS = 3
# shortcut: one page of 260 weeks (5 years) per contract, no cursor; add one for longer contracts.
_MAX_WEEKS = 260
_COLUMNS = sql.SQL(
    "id, contract_id, week_start, hours, submitted_on, approved_on, created_at, version"
)


class DuplicateWeekError(AppError):
    status = 409
    code = "conflict"
    message = "This contract already has a timesheet for that week."


# UTC+14 (Kiribati) is the furthest ahead: a date up to that day is "today" somewhere on Earth.
_AHEAD = timedelta(hours=14)


def utc_now() -> datetime:
    """The one clock here, so tests can set it."""
    return datetime.now(UTC)


def working_days_between(start: date, end: date) -> int:
    """Monday-to-Friday days after start, up to and including end."""
    days = 0
    day = start + timedelta(days=1)
    while day <= end:
        days += day.weekday() < 5
        day += timedelta(days=1)
    return days


def _out(row: dict[str, Any]) -> TimesheetOut:
    waited = 0
    if row["approved_on"] is not None:
        status = "approved"
    elif row["submitted_on"] is None:
        status = "draft"
    else:
        waited = working_days_between(row["submitted_on"], utc_now().date())
        status = "waiting_too_long" if waited > WAIT_DAYS else "submitted"
    return TimesheetOut.model_validate(row | {"status": status, "working_days_waiting": waited})


async def _rows(
    conn: AsyncConnection, workspace_id: UUID, where: str, params: tuple[Any, ...], tail: str = ""
) -> list[dict[str, Any]]:
    """where and tail are fixed SQL from this module, never user text; values go in params."""
    query = sql.SQL("SELECT {} FROM timesheets WHERE workspace_id = %s AND {} {}").format(
        _COLUMNS, sql.SQL(where), sql.SQL(tail)
    )
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, (workspace_id, *params))
        return await cur.fetchall()


def _check_dates(week_start: date, submitted: date | None, approved: date | None) -> None:
    # Somebody east of UTC may already be on the next day: their "today" is never the future.
    latest = (utc_now() + _AHEAD).date()
    if submitted is not None and not week_start <= submitted <= latest:
        raise rates.FieldError(
            ["body", "submitted_on"], "A week is submitted after it starts, and not in the future."
        )
    if approved is not None and (submitted is None or approved < submitted):
        raise rates.FieldError(
            ["body", "approved_on"], "A week is approved on or after the day it was submitted."
        )
    if approved is not None and approved > latest:
        raise rates.FieldError(["body", "approved_on"], "An approval date cannot be in the future.")


async def create(pool: AsyncConnectionPool, who: Principal, wanted: TimesheetIn) -> TimesheetOut:
    if wanted.week_start.weekday() != 0:
        raise rates.FieldError(["body", "week_start"], "A week starts on a Monday.")
    _check_dates(wanted.week_start, wanted.submitted_on, None)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await offers.owns(conn, who.workspace_id, "contracts", wanted.contract_id):
            raise NotFoundError
        try:
            cur = await conn.execute(
                "INSERT INTO timesheets (workspace_id, user_id, contract_id, week_start, hours,"
                " submitted_on) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    who.workspace_id,
                    who.user_id,
                    wanted.contract_id,
                    wanted.week_start,
                    wanted.hours,
                    wanted.submitted_on,
                ),
            )
        except errors.UniqueViolation:
            raise DuplicateWeekError from None
        made = await cur.fetchone()
        if made is None:
            raise RuntimeError("timesheet insert returned no row")
        rows = await _rows(conn, who.workspace_id, "id = %s", (made[0],))
    return _out(rows[0])


async def update(
    pool: AsyncConnectionPool,
    who: Principal,
    timesheet_id: UUID,
    change: TimesheetPatch,
    version: int | None = None,
) -> TimesheetOut:
    values = change.model_dump(exclude_unset=True)
    if values.get("hours", 0) is None:
        values.pop("hours")  # hours is required; null means "leave it"
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await _rows(conn, who.workspace_id, "id = %s", (timesheet_id,), "FOR UPDATE")
        if not rows:
            raise NotFoundError
        check_version(version, rows[0]["version"])
        merged = rows[0] | values
        _check_dates(merged["week_start"], merged["submitted_on"], merged["approved_on"])
        await conn.execute(
            "UPDATE timesheets SET hours = %s, submitted_on = %s, approved_on = %s,"
            " version = version + 1 WHERE workspace_id = %s AND id = %s",
            (
                merged["hours"],
                merged["submitted_on"],
                merged["approved_on"],
                who.workspace_id,
                timesheet_id,
            ),
        )
        rows = await _rows(conn, who.workspace_id, "id = %s", (timesheet_id,))
    return _out(rows[0])


async def delete(
    pool: AsyncConnectionPool, who: Principal, timesheet_id: UUID, version: int | None = None
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if version is not None:
            rows = await _rows(conn, who.workspace_id, "id = %s", (timesheet_id,), "FOR UPDATE")
            if not rows:
                raise NotFoundError
            check_version(version, rows[0]["version"])
        cur = await conn.execute(
            "DELETE FROM timesheets WHERE workspace_id = %s AND id = %s",
            (who.workspace_id, timesheet_id),
        )
    if cur.rowcount != 1:
        raise NotFoundError


async def list_for(
    pool: AsyncConnectionPool, who: Principal, contract_id: UUID
) -> TimesheetListOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await offers.owns(conn, who.workspace_id, "contracts", contract_id):
            raise NotFoundError
        rows = await _rows(
            conn,
            who.workspace_id,
            "contract_id = %s",
            (contract_id, _MAX_WEEKS),
            "ORDER BY week_start DESC LIMIT %s",
        )
    return TimesheetListOut(items=[_out(r) for r in rows])

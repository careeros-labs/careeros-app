"""The tracker: save a job, list applications, move one to another stage."""

import csv
import io
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID, uuid7

from psycopg import AsyncConnection, errors
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.applications import repo
from careeros_api.applications.schemas import (
    ApplicationJobOut,
    ApplicationListOut,
    ApplicationOut,
    EventIn,
    JobWorkplace,
    MyApplication,
    TimelineEventOut,
    TimelineOut,
)
from careeros_api.identity import Principal
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    ApplicationHasHistoryError,
    ConflictError,
    IdempotencyKeyReusedError,
    NotFoundError,
)
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.platform.spreadsheet import safe_cell
from careeros_api.receipts import service as receipts


async def save_job(
    pool: AsyncConnectionPool, who: Principal, job_id: UUID
) -> tuple[ApplicationOut, bool]:
    """Returns the application and whether it is new. Saving a job twice gives the same one."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.job_is_visible(conn, job_id):
            raise NotFoundError
        application_id, created = await repo.create(conn, who.workspace_id, who.user_id, job_id)
        if created:
            await activity.record(conn, "job.save", job_id=job_id, application_id=application_id)
        return await _load(conn, who.workspace_id, application_id), created


async def unsave(pool: AsyncConnectionPool, who: Principal, application_id: UUID) -> None:
    """Undoes a save while the job is only saved. 404 for anyone else's; 409 once it has history
    (a step, a note, an interview, an offer, a contract, mail or a receipt)."""
    try:
        async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
            if await repo.delete_saved(conn, who.workspace_id, who.user_id, application_id):
                return
            await _load(conn, who.workspace_id, application_id)  # 404 when it is not theirs
    except errors.ForeignKeyViolation:
        raise ApplicationHasHistoryError from None  # mail or a receipt still points at it
    raise ApplicationHasHistoryError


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
        if result == "changed" and stage == "applied":
            await on_applied(conn, who.workspace_id, who.user_id, application_id)
        return await _load(conn, who.workspace_id, application_id)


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


async def export_csv(pool: AsyncConnectionPool, who: Principal) -> str:
    """Every application of the workspace as CSV text for Excel: a BOM first, CRLF line ends."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        found = await repo.export_rows(conn, who.workspace_id)
    await legal_log.record(
        "data.export",
        "ok",
        actor_id=who.user_id,
        workspace_id=who.workspace_id,
        object_type="applications",
    )
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for row in found:
        writer.writerow(
            safe_cell(value)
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


async def applications_by_id(
    conn: AsyncConnection, workspace_id: UUID, application_ids: list[UUID]
) -> dict[UUID, ApplicationOut]:
    rows = await repo.get_many(conn, workspace_id, application_ids)
    return {row["id"]: _out(row) for row in rows}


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


async def add_event(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    application_id: UUID,
    body: EventIn,
    key: UUID | None,
) -> tuple[TimelineEventOut, bool]:
    """A note, a follow-up sent, a reply received or a snooze. Never moves the stage.
    Returns the row and whether it is new: a repeated Idempotency-Key gives the first row."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.owner(conn, who.workspace_id, application_id)
        if owner is None:
            raise NotFoundError
        event_id = uuid7()
        sealed = None
        if body.note:  # the person's own words: stored only sealed with the owner's data key
            dek = await crypto.data_key(conn, kek, owner)
            sealed = crypto.seal(dek, body.note.encode(), note_ad(who, owner, event_id))
        row = await repo.add_event(
            conn,
            {
                "id": event_id,
                "workspace_id": who.workspace_id,
                "application_id": application_id,
                "type": body.type,
                "note_enc": sealed,
                "data": {"remind_on": body.remind_on.isoformat()} if body.remind_on else None,
                "idempotency_key": key,
            },
        )
        if row is not None:
            if body.type == "reply_received":
                await activity.record(conn, "app.reply", application_id=application_id)
            return _event_out(row, body.note), True
        # shortcut: keys are kept with their row for good, not 24 hours; fine for a timeline.
        earlier = await repo.event_by_key(conn, who.workspace_id, key) if key else None
        if earlier is None:
            raise RuntimeError("timeline row with this key vanished")
        same = earlier["application_id"] == application_id
        out = _event_out(earlier, await _note(conn, kek, who, owner, earlier) if same else None)
        if not same or (out.type, out.note, out.remind_on) != (
            body.type,
            body.note,
            body.remind_on,
        ):
            raise IdempotencyKeyReusedError
        return out, False


async def mark_applied(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, job_id: UUID
) -> None:
    """For autopilot's "I applied": no application or a saved one becomes applied, with its
    version and timeline row like a move; applied or any later stage stays as it is."""
    application_id, _ = await repo.create(conn, workspace_id, user_id, job_id)
    row = await repo.get(conn, workspace_id, application_id)
    if row is None or row["stage"] != "saved":
        return
    if await repo.change_stage(conn, workspace_id, application_id, row["version"], "applied") in (
        "stale",
        "missing",
    ):
        raise ConflictError
    await on_applied(conn, workspace_id, user_id, application_id)


async def on_applied(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, application_id: UUID
) -> None:
    """What every move to applied does in its transaction: the posting copy and the activity."""
    await receipts.snapshot_on_apply(conn, workspace_id, user_id, application_id)
    await activity.record(conn, "app.applied", application_id=application_id)


async def round_added(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID, round_id: UUID
) -> None:
    """For interviews: one timeline row when a round is added to an application."""
    await repo.add_event(
        conn,
        {
            "id": uuid7(),
            "workspace_id": workspace_id,
            "application_id": application_id,
            "type": "round_added",
            "note_enc": None,
            "data": {"round_id": str(round_id)},
            "idempotency_key": None,
        },
    )
    await activity.record(conn, "interview.scheduled", application_id=application_id)


async def timeline(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, application_id: UUID
) -> TimelineOut:
    """Every row of one application's timeline, newest first."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        owner = await repo.owner(conn, who.workspace_id, application_id)
        if owner is None:
            raise NotFoundError
        rows = await repo.timeline(conn, who.workspace_id, application_id)
        dek = await crypto.data_key(conn, kek, owner)
    items = []
    for row in rows:
        sealed = row["note_enc"]
        note = crypto.unseal(dek, sealed, note_ad(who, owner, row["id"])) if sealed else None
        items.append(_event_out(row, note.decode() if note else None))
    return TimelineOut(items=items)


async def _note(
    conn: AsyncConnection, kek: Kek, who: Principal, owner: UUID, row: dict[str, Any]
) -> str | None:
    if not row["note_enc"]:
        return None
    dek = await crypto.data_key(conn, kek, owner)
    return crypto.unseal(dek, row["note_enc"], note_ad(who, owner, row["id"])).decode()


def note_ad(who: Principal, owner: UUID, event_id: UUID) -> bytes:
    return crypto.bound_to("application_events", "note_enc", who.workspace_id, owner, event_id)


def _event_out(row: dict[str, Any], note: str | None) -> TimelineEventOut:
    data = row["data"] or {}
    return TimelineEventOut(
        id=row["id"],
        type=row["type"],
        at=row["at"],
        actor=row["actor"],
        from_stage=row["from_stage"],
        to_stage=row["to_stage"],
        note=note,
        remind_on=data.get("remind_on"),
        round_id=data.get("round_id"),
        reason=_by_mail(row, data["category"]) if "category" in data else None,
        imported=bool(data.get("imported")),
    )


def _by_mail(row: dict[str, Any], category: str) -> str:
    if row.get("mail_from") is None:
        return f"Moved by mail: {category}"
    at = row["mail_at"]
    return f"Moved by mail from {row['mail_from']} on {at.day} {at:%b %Y}: {category}"

"""The tracker: save a job, list applications, move one to another stage."""

import csv
import io
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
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
    EventIn,
    JobWorkplace,
    ListFilters,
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
    ViewCapReachedError,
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
    (a step, a note, an interview, an offer, a contract, a receipt or mail)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.lock_own(conn, who.workspace_id, who.user_id, application_id):
            raise NotFoundError
        if not await repo.delete_saved(conn, who.workspace_id, who.user_id, application_id):
            raise ApplicationHasHistoryError


async def create_from_mail(
    conn: AsyncConnection, who: Principal, job_id: UUID, stage: str, mail_id: UUID
) -> tuple[UUID, bool]:
    """Track on a mail: the person's application for the job, made "saved" and then moved to
    `stage` (the database only lets a saved application be deleted, and the undo needs that).
    Returns (application id, created); an application the person already has is left alone."""
    application_id, created = await repo.create(
        conn, who.workspace_id, who.user_id, job_id, "saved", mail_id=mail_id
    )
    if created:
        data = {repo.TRACKED: str(mail_id)}
        await repo.change_stage(conn, who.workspace_id, application_id, 1, stage, data)
        await activity.record(conn, "job.save", job_id=job_id, application_id=application_id)
    return application_id, created


async def delete_made_by_mail(
    conn: AsyncConnection, who: Principal, application_id: UUID, mail_id: UUID
) -> bool | None:
    """Undo of Track, after the mail was unlinked. None: that mail's Track did not make this
    application, so it stays. True: it did and nothing else happened to it, so it is deleted.
    False: something happened since (the caller must roll back: the move back to saved is not
    kept)."""
    version = await repo.tracked_version(
        conn, who.workspace_id, who.user_id, application_id, mail_id
    )
    if version is None:
        return None
    data = {repo.TRACKED: str(mail_id)}
    await repo.change_stage(conn, who.workspace_id, application_id, version, "saved", data)
    return await repo.delete_saved(
        conn, who.workspace_id, who.user_id, application_id, made_by_mail=mail_id
    )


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
        if result == "changed" and stage == "applied":
            await on_applied(conn, who.workspace_id, who.user_id, application_id)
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
    """application id → the application with its stage; ids from another workspace are left out."""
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

"""Export all my data, and delete my account (book api.md §12 `POST /me/export`, `DELETE /me`;
data.md §7 "Deleted account"; security.md §4.1 and §5.3).

The export is one JSON file of everything the person owns. Sealed values (work status, contact
details, resume text, interview notes, timeline notes, journal entries) are opened only by the
owning modules' own functions, and the finished file is sealed again with the person's data key
until it is fetched or expires.

Deleting waits 30 days (the date is set by the database, so it cannot be cut short), then the
worker shreds the person's data key and erases every row of theirs in one transaction.
"""

import json
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2
from psycopg_pool import AsyncConnectionPool

from careeros_api.account import repo
from careeros_api.account.schemas import DeletionOut, ExportOut, ExportStatus
from careeros_api.applications import ListFilters, list_applications, list_views, timeline
from careeros_api.autopilot import get_settings as autopilot_settings
from careeros_api.autopilot import list_runs as autopilot_runs
from careeros_api.calls import every_call
from careeros_api.contacts import list_people
from careeros_api.followups import get_waits
from careeros_api.identity import Principal, account_of
from careeros_api.interviews import rounds_of_application
from careeros_api.jobs.saved import list_searches
from careeros_api.journal import list_entries
from careeros_api.mail import revoke_grant
from careeros_api.plan import stored_plan
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.pagination import MAX_LIMIT
from careeros_api.profile import (
    get_contact,
    get_preferences,
    list_profiles,
    list_resumes,
    resume_lines,
)
from careeros_api.referrals import every_referral
from careeros_api.watches import list_watches

EXPORT_LIFETIME = timedelta(hours=24)
# An export not ready by then counts as failed; the person may ask again.
EXPORT_GIVE_UP = timedelta(days=1)
# Sending all data out and deleting the account need a sign-in this recent (book api.md §3.3).
RECENT_SIGN_IN = timedelta(minutes=10)
FORMAT = "careeros-export-1"


class ReauthRequiredError(AppError):
    status = 403
    code = "reauth_required"
    message = "Sign in again first: this needs a sign-in from the last 10 minutes."


def export_status(row: dict[str, Any], now: datetime) -> ExportStatus:
    if row["ready_at"] is None:
        return "preparing" if now - row["requested_at"] < EXPORT_GIVE_UP else "failed"
    return "ready" if now < row["expires_at"] else "expired"


async def require_recent_sign_in(pool: AsyncConnectionPool, who: Principal, now: datetime) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=None) as conn:
        signed_in = await repo.signed_in_at(conn, who.session_hash)
    if signed_in is None or now - signed_in > RECENT_SIGN_IN:
        raise ReauthRequiredError


async def request_export(pool: AsyncConnectionPool, who: Principal, now: datetime) -> ExportOut:
    """The worker builds it next. Old finished or failed exports of the person go now (the
    scheduler already wiped expired files)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.drop_old_exports(conn, who.user_id, EXPORT_GIVE_UP)
        row = await repo.add_export(conn, who.workspace_id, who.user_id)
    return ExportOut(**row, status=export_status(row, now))


async def get_export(
    pool: AsyncConnectionPool, who: Principal, export_id: UUID, now: datetime
) -> ExportOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get_export(conn, export_id)
    if row is None:
        raise NotFoundError
    row.pop("body_enc")
    return ExportOut(**row, status=export_status(row, now))


async def export_file(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, export_id: UUID, now: datetime
) -> bytes:
    """The JSON file, while it is ready; another person's export is not found."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.get_export(conn, export_id)
        if row is None or export_status(row, now) != "ready":
            raise NotFoundError
        dek = await crypto.data_key(conn, kek, who.user_id)
    return crypto.unseal(dek, row["body_enc"], _export_ad(who, export_id))


async def store_export(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, export_id: UUID, body: bytes
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, who.user_id)
        sealed = crypto.seal(dek, body, _export_ad(who, export_id))
        await repo.finish_export(conn, export_id, sealed, EXPORT_LIFETIME)


async def build_export(pool: AsyncConnectionPool, kek: Kek, who: Principal, now: datetime) -> bytes:
    """Everything the person owns, through each module's own read functions."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        email, name = await account_of(conn, who.user_id)
        consents = await repo.consents(conn, who.user_id)
        captured = await repo.captured_jobs(conn, who.workspace_id)
    profiles = []
    for profile in await list_profiles(pool, who):
        preferences = await get_preferences(pool, kek, who, profile.id)
        contact = await get_contact(pool, kek, who, profile.id)
        profiles.append(
            profile.model_dump(mode="json")
            | {"preferences": preferences.model_dump(mode="json")}
            | {"contact": contact.model_dump(mode="json")}
        )
    resumes = []
    for resume in await list_resumes(pool, who):
        lines = await resume_lines(pool, kek, who, resume.id)
        resumes.append(resume.model_dump(mode="json") | lines.model_dump(mode="json"))
    data = {
        "format": FORMAT,
        "exported_at": now,
        "account": {"id": who.user_id, "email": email, "name": name},
        "profiles": profiles,
        "resumes": resumes,
        "applications": await _applications(pool, kek, who),
        "follow_up_settings": (await get_waits(pool, who)).model_dump(mode="json"),
        "autopilot": {
            "settings": (await autopilot_settings(pool, who)).model_dump(mode="json"),
            "runs": await _autopilot_runs(pool, who),
        },
        "saved_searches": [s.model_dump(mode="json") for s in await list_searches(pool, who)],
        "application_views": [v.model_dump(mode="json") for v in await list_views(pool, who)],
        "watches": (await list_watches(pool, who)).model_dump(mode="json")["items"],
        "consents": consents,
        "captured_jobs": captured,
        "contacts": await _contacts(pool, kek, who),
        "calls": [c.model_dump(mode="json") for c in await every_call(pool, kek, who)],
        "referrals": [r.model_dump(mode="json") for r in await every_referral(pool, kek, who)],
        "journal": await _journal(pool, kek, who),
        "plan": await stored_plan(pool, who),
    }
    return json.dumps(data, ensure_ascii=False, indent=2, default=_plain).encode()


async def _applications(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    # The list leaves archived ones out by default; they are the person's data too.
    for filters in (ListFilters(), ListFilters(archived=True)):
        cursor = None
        while True:
            page = await list_applications(pool, who, filters, cursor, MAX_LIMIT)
            for application in page.items:
                rounds = await rounds_of_application(pool, kek, who, application.id)
                events = await timeline(pool, kek, who, application.id)
                found.append(
                    application.model_dump(mode="json")
                    | {"interview_rounds": rounds.model_dump(mode="json")["items"]}
                    | {"timeline": events.model_dump(mode="json")["items"]}
                )
            if page.next_cursor is None:
                break
            cursor = page.next_cursor
    return found


async def _contacts(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = await list_people(pool, kek, who, cursor, MAX_LIMIT)
        found += [person.model_dump(mode="json") for person in page.items]
        if page.next_cursor is None:
            return found
        cursor = page.next_cursor


async def _journal(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = await list_entries(pool, kek, who, cursor, MAX_LIMIT)
        found += [entry.model_dump(mode="json") for entry in page.items]
        if page.next_cursor is None:
            return found
        cursor = page.next_cursor


async def _autopilot_runs(pool: AsyncConnectionPool, who: Principal) -> list[dict[str, Any]]:
    # same shape as _applications: every page of the list
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = await autopilot_runs(pool, who, None, cursor, MAX_LIMIT)
        found += [run.model_dump(mode="json") for run in page.items]
        if page.next_cursor is None:
            return found
        cursor = page.next_cursor


def _plain(value: object) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _export_ad(who: Principal, export_id: UUID) -> bytes:
    return crypto.bound_to("account_exports", "body_enc", who.workspace_id, who.user_id, export_id)


async def request_deletion(pool: AsyncConnectionPool, who: Principal) -> DeletionOut:
    """Asking again while a request is open returns the same request. Connected apps (the
    extension) lose access now; the web sign-in stays so the person can still cancel."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.add_deletion(conn, who.workspace_id, who.user_id)
        await repo.revoke_grants(conn)
        row = await repo.open_deletion(conn, who.user_id)
    if row is None:
        raise RuntimeError("deletion request vanished after insert")
    return DeletionOut(**row)


async def get_deletion(pool: AsyncConnectionPool, who: Principal) -> DeletionOut | None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.open_deletion(conn, who.user_id)
    return DeletionOut(**row) if row else None


async def cancel_deletion(pool: AsyncConnectionPool, who: Principal) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if not await repo.cancel_deletion(conn, who.user_id):
            raise NotFoundError


async def erase_account(
    pool: AsyncConnectionPool,
    kek: Kek,
    google_http: httpx2.AsyncClient,
    deletion_id: UUID,
    user_id: UUID,
) -> bool:
    """Asks Google to forget the person's mail grant while the token can still be opened, then
    shreds the key and erases the person, together or not at all. False = not due, cancelled or
    already done."""
    async with scoped_tx(pool, user_id=user_id, workspace_id=None) as conn:
        workspace_id = await repo.due_deletion_workspace(conn, deletion_id)
    if workspace_id is None:
        return False
    # Outside any transaction: a slow Google must not hold the deletion row locked.
    who = Principal(user_id=user_id, workspace_id=workspace_id, session_hash=b"")
    await revoke_grant(pool, kek, google_http, who)
    async with scoped_tx(pool, user_id=user_id, workspace_id=None) as conn:
        if not await repo.lock_due_deletion(conn, deletion_id):
            return False
        # Today the key row also goes with the person; the shred is what still works once keys
        # live in their own key store, out of reach of the cascade (book data.md §6).
        await crypto.shred(conn, user_id)
        if not await repo.erase(conn, deletion_id):
            raise RuntimeError("account_erase refused a request that was due")
    return True

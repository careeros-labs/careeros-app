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
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.account import repo
from careeros_api.account.schemas import (
    DataCount,
    DataCountsOut,
    DeletionOut,
    ExportOut,
    ExportStatus,
)
from careeros_api.activity import export_activity
from careeros_api.applications import ListFilters, list_applications, list_views, timeline
from careeros_api.apply_runs import service as apply_runs
from careeros_api.autopilot import get_levels as autopilot_levels
from careeros_api.autopilot import get_settings as autopilot_settings
from careeros_api.autopilot import list_runs as autopilot_runs
from careeros_api.autopilot import my_switch
from careeros_api.autopilot.effort import export_minutes
from careeros_api.availability import export_availability
from careeros_api.calls import every_call
from careeros_api.channels.service import export_plans
from careeros_api.contacts import list_people
from careeros_api.events.service import export_events
from careeros_api.evidence.case_studies import export_case_studies
from careeros_api.evidence.service import export_evidence
from careeros_api.fill_map.service import own_rows as fill_map_rows
from careeros_api.followups import get_waits
from careeros_api.identity import Principal, account_of
from careeros_api.interviews import rounds_of_application
from careeros_api.jobs.excludes import export_excludes
from careeros_api.jobs.saved import list_searches
from careeros_api.journal import list_entries
from careeros_api.live import publish
from careeros_api.mail import revoke_grant
from careeros_api.mail.export import export_mail
from careeros_api.offers.export import export_money
from careeros_api.plan import stored_plan
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.platform.pagination import MAX_LIMIT
from careeros_api.profile import (
    export_engagements,
    get_contact,
    get_preferences,
    list_profiles,
    list_resumes,
    resume_lines,
)
from careeros_api.receipts.service import export_receipts
from careeros_api.referrals import every_referral
from careeros_api.roles.briefs import export_briefs
from careeros_api.signals.service import export_signals
from careeros_api.status import clocks as work_permits
from careeros_api.status.money import export_money_clock
from careeros_api.support_tickets.service import export_tickets
from careeros_api.tailor.export import export_tailoring
from careeros_api.today import digest
from careeros_api.trust import screener
from careeros_api.watches import list_watches
from careeros_api.weeks.service import every_week

EXPORT_LIFETIME = timedelta(hours=24)
# An export not ready by then counts as failed; the person may ask again.
EXPORT_GIVE_UP = timedelta(days=1)
# Sending all data out and deleting the account need a sign-in this recent (book api.md §3.3).
RECENT_SIGN_IN = timedelta(minutes=10)
FORMAT = "careeros-export-1"
# Every table whose rows reach the export, and the section they appear in. A test fails when a
# table with a person's rows is neither here nor in its NOT_EXPORTED list.
EXPORTED = {
    "profiles": "profiles",
    "profile_facts": "profiles",
    "resumes": "resumes",
    "applications": "applications",
    "application_events": "applications",
    "interview_rounds": "applications",
    "apply_runs": "applications",
    "saved_searches": "saved_searches",
    "consents": "consents",
    "jobs": "captured_jobs",
    "follow_up_settings": "follow_up_settings",
    "digest_settings": "digest.settings",
    "today_digests": "digest.digests",
    "reviewed_weeks": "reviewed_weeks",
    "availability_windows": "availability",
    "rtr_records": "money.rtrs",
    "vendor_records": "money.vendors",
    "offers": "money.offers",
    "contracts": "money.contracts",
    "contract_extensions": "money.contracts",
    "timesheets": "money.contracts",
    "contract_start_steps": "money.contracts",
    "start_check_off": "money.start_check_on",
    "invoices": "money.invoices",
    "insurance_policies": "money.insurance",
    "contract_insurance": "money.contracts",
    "status_dates": "work_permits",
    "status_unemployment": "work_permits",
    "money_profile": "money_clock",
    "application_receipts": "receipts",
    "channel_plans": "channel_plans",
    "evidence": "evidence",
    "resume_engagements": "resume_engagements",
    "case_studies": "case_studies",
    "project_briefs": "project_briefs",
    "hiring_signals": "hiring_signals",
    "search_excludes": "search_excludes",
    "vendor_screens": "vendor_screens",
    "events": "events",
    "mail_accounts": "mail.mailbox",
    "mail_messages": "mail.messages",
    "mail_job_sources": "mail.job_sources",
    "mail_suggestions": "mail.suggestions",
    "autopilot_settings": "autopilot.settings",
    "autopilot_runs": "autopilot.runs",
    "autonomy_levels": "autopilot.levels",
    "kill_switches": "autopilot.switch",
    "passed_jobs": "passed_jobs",
    "tailor_runs": "tailoring.runs",
    "documents": "tailoring.documents",
    "document_changes": "tailoring.documents",
    "resume_pins": "tailoring.pins",
    "action_events": "activity",
    "active_minutes": "active_minutes",
    "plans": "plan",
    "application_views": "application_views",
    "watches": "watches",
    "contacts": "contacts",
    "contact_applications": "contacts",
    "calls": "calls",
    "call_applications": "calls",
    "promises": "calls",
    "referral_asks": "referrals",
    "journal_entries": "journal",
    "support_tickets": "support_tickets",
    "support_ticket_replies": "support_tickets",
    "question_confirmations": "fill.question_map",
}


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
        if await repo.finish_export(conn, export_id, sealed, EXPORT_LIFETIME):
            done = {"task_id": str(export_id), "state": "succeeded"}
            await publish(conn, who.workspace_id, who.user_id, "task.done", done)


GRACE_DATES_NOTE = (
    "For a TN or E-3 status (work_status_detail), h1b_last_work_day and h1b_i94_end in "
    "preferences are the last day of work and the I-94 end date for the grace period. The key "
    "names say H-1B only because they were first used for H-1B."
)


async def build_export(pool: AsyncConnectionPool, kek: Kek, who: Principal, now: datetime) -> bytes:
    """Everything the person owns, through each module's own read functions."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        email, name = await account_of(conn, who.user_id)
        consents = await repo.consents(conn, who.user_id)
        captured = await repo.captured_jobs(conn, who.workspace_id)
        passed = await repo.passed_jobs(conn, who.workspace_id, who.user_id)
    profiles = []
    for profile in await list_profiles(pool, who):
        preferences = await get_preferences(pool, kek, who, profile.id)
        contact = await get_contact(pool, kek, who, profile.id)
        note = {"grace_dates_note": GRACE_DATES_NOTE} if preferences.work_status_detail else {}
        profiles.append(
            profile.model_dump(mode="json")
            | {"preferences": preferences.model_dump(mode="json")}
            | note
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
        "digest": {
            "settings": (await digest.get_settings(pool, who)).model_dump(mode="json"),
            "digests": [d.model_dump(mode="json") for d in await digest.every_digest(pool, who)],
        },
        "reviewed_weeks": await every_week(pool, who),
        "availability": await export_availability(pool, who),
        "autopilot": {
            "settings": (await autopilot_settings(pool, who)).model_dump(mode="json"),
            "runs": await _autopilot_runs(pool, who),
            "levels": (await autopilot_levels(pool, who)).model_dump(mode="json")["tasks"],
            "switch": await my_switch(pool, who),
        },
        "saved_searches": [s.model_dump(mode="json") for s in await list_searches(pool, who)],
        "application_views": [v.model_dump(mode="json") for v in await list_views(pool, who)],
        "watches": (await list_watches(pool, who)).model_dump(mode="json")["items"],
        "consents": consents,
        "captured_jobs": captured,
        "contacts": await _contacts(pool, kek, who),
        "calls": [c.model_dump(mode="json") for c in await every_call(pool, kek, who)],
        "referrals": [r.model_dump(mode="json") for r in await every_referral(pool, kek, who)],
        "fill": {"question_map": await fill_map_rows(pool, who)},
        "journal": await _journal(pool, kek, who),
        "plan": await stored_plan(pool, who),
        "passed_jobs": passed,
        "tailoring": await export_tailoring(pool, kek, who),
        "money": await export_money(pool, kek, who),
        "work_permits": (await work_permits.status(pool, kek, who)).model_dump(mode="json"),
        "money_clock": await export_money_clock(pool, kek, who),
        "receipts": await export_receipts(pool, kek, who),
        "channel_plans": await export_plans(pool, who),
        "evidence": await export_evidence(pool, kek, who),
        "resume_engagements": await export_engagements(pool, kek, who),
        "case_studies": await export_case_studies(pool, kek, who),
        "project_briefs": await export_briefs(pool, who),
        "hiring_signals": await export_signals(pool, who),
        "support_tickets": await export_tickets(pool, who),
        "search_excludes": await export_excludes(pool, who),
        "vendor_screens": await screener.export(pool, who),
        "events": await export_events(pool, who),
        "mail": await export_mail(pool, kek, who),
        "activity": await export_activity(pool, who),
        "active_minutes": await export_minutes(pool, who),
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
                runs = await apply_runs.of_application(pool, who, application.id)
                found.append(
                    application.model_dump(mode="json")
                    | {"interview_rounds": rounds.model_dump(mode="json")["items"]}
                    | {"timeline": events.model_dump(mode="json")["items"]}
                    | {"apply_runs": runs.model_dump(mode="json")["items"]}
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
        # The key row also goes with the person (cascade); the shred is written down in
        # key_shreds, so a restore from backups shreds the key again (CO-PRIV-04).
        await crypto.shred(conn, user_id)
        if not await repo.erase(conn, deletion_id):
            raise RuntimeError("account_erase refused a request that was due")
    return True


# CO-UX-11: what a delete takes with it, in the person's words. (key, one, many); a fixed order.
COUNTED = (
    ("applications", "application", "applications"),
    ("interview_rounds", "interview round", "interview rounds"),
    ("resumes", "resume", "resumes"),
    ("mail_messages", "kept job email", "kept job emails"),
    ("evidence", "story", "stories"),
    ("case_studies", "case study", "case studies"),
    ("saved_searches", "saved search", "saved searches"),
    ("offers", "offer", "offers"),
    ("contracts", "contract", "contracts"),
    ("rtr_records", "RTR record", "RTR records"),
)


async def data_counts(pool: AsyncConnectionPool, who: Principal) -> DataCountsOut:
    """One count per kind, of this person's own rows only."""
    one = sql.SQL("(SELECT count(*) FROM {} WHERE workspace_id = %s AND user_id = %s)")
    query = sql.SQL("SELECT {}").format(
        sql.SQL(", ").join(one.format(sql.Identifier(key)) for key, _, _ in COUNTED)
    )
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(query, [who.workspace_id, who.user_id] * len(COUNTED))
        row = await cur.fetchone()
    counts = row or (0,) * len(COUNTED)
    return DataCountsOut(
        items=[
            DataCount(key=key, label=single if n == 1 else many, count=n)
            for (key, single, many), n in zip(COUNTED, counts, strict=True)
            if n
        ]
    )

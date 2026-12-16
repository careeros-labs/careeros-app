"""SQL for mail sync. Everything runs as careeros_app inside one person's workspace scope."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from careeros_api import mailrules
from careeros_api.jobs import repo as jobs_repo
from careeros_api.mail import triage
from careeros_api.mail.reader import Fetched
from careeros_api.mail.signals import Candidate, Signals
from careeros_api.mailjobs import MailJob
from careeros_api.mailjobs.message import sender_of
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.trust.screener import MUTED_MAIL

MAIL_SOURCE = jobs_repo.MAIL_SOURCE
# Alert jobs made from mail received longer ago than this start closed (read late, by a backfill).
OLD_MAIL_JOB = timedelta(days=30)


@dataclass(frozen=True)
class Account:
    id: UUID
    refresh_token: str = field(repr=False)
    history_id: str | None
    pending_ids: list[str]  # new mail from history still to read, oldest first
    pending_history_id: str | None  # where history_id moves once none are left
    backfill_ids: list[str] = field(default_factory=list)  # older mail still to read


@dataclass(frozen=True)
class Scope:
    workspace_id: UUID
    user_id: UUID


async def account(conn: AsyncConnection, kek: Kek, who: Scope) -> Account | None:
    """The mailbox to sync, or None when there is none, it is paused, it needs a reconnect, or its
    token can no longer be opened (then it is marked as needing a reconnect)."""
    cur = await conn.execute(
        "SELECT id, token_enc, history_id, pending_ids, pending_history_id, backfill_ids"
        " FROM mail_accounts"
        " WHERE workspace_id = %s AND user_id = %s AND NOT needs_reconnect AND NOT paused",
        (who.workspace_id, who.user_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    bound = crypto.bound_to("mail_accounts", "token_enc", who.workspace_id, who.user_id, row[0])
    try:
        dek = await crypto.data_key(conn, kek, who.user_id)
        token = crypto.unseal(dek, row[1], bound).decode()
    except crypto.UnreadableError:
        await needs_reconnect(
            conn, who, {"result": "reconnect", "at": datetime.now(UTC).isoformat()}
        )
        return None
    return Account(row[0], token, row[2], list(row[3]), row[4], list(row[5]))


async def paused(conn: AsyncConnection, who: Scope) -> bool:
    cur = await conn.execute(
        "SELECT paused FROM mail_accounts WHERE workspace_id = %s AND user_id = %s",
        (who.workspace_id, who.user_id),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def needs_reconnect(conn: AsyncConnection, who: Scope, run: dict[str, Any]) -> None:
    await conn.execute(
        "UPDATE mail_accounts SET needs_reconnect = true, last_run = %s"
        " WHERE workspace_id = %s AND user_id = %s",
        (Jsonb(run), who.workspace_id, who.user_id),
    )


async def quick_checked(conn: AsyncConnection, who: Scope) -> None:
    await conn.execute(
        "UPDATE mail_accounts SET quick_checked_at = now()"
        " WHERE workspace_id = %s AND user_id = %s",
        (who.workspace_id, who.user_id),
    )


async def rest_quick_checks(conn: AsyncConnection, who: Scope, until: datetime) -> None:
    await conn.execute(
        "UPDATE mail_accounts SET quick_check_after = %s WHERE workspace_id = %s AND user_id = %s",
        (until, who.workspace_id, who.user_id),
    )


async def still_connected(conn: AsyncConnection, who: Scope, account_id: UUID) -> bool:
    """Locks the mailbox row until the transaction ends, so a disconnect waits for this write or
    has already happened (then nothing read in this run is stored)."""
    cur = await conn.execute(
        "SELECT 1 FROM mail_accounts WHERE id = %s AND workspace_id = %s AND user_id = %s"
        " FOR UPDATE",
        (account_id, who.workspace_id, who.user_id),
    )
    return await cur.fetchone() is not None


async def progress(
    conn: AsyncConnection,
    who: Scope,
    left: list[str],
    next_history_id: str,
    run: dict[str, Any],
    *,
    finished: bool,
    backfill: list[str],
    listed: int | None = None,
    started: str | None = None,
) -> int:
    """Saves what is left to read: left = new mail from history (history_id moves once none of
    it is left), backfill = older mail. A run that Gmail stopped (finished=False) keeps
    last_sync_at as it was. listed: how many a new 12-month listing found; kept until no older
    mail is left, to show how far reading it has got. Returns the skip streak: +1 when the run
    left a mail out, 0 after a clean finished run, unchanged when it stopped without leaving any
    out. started: the history id the run began with; when "Read older mail again" cleared it
    meanwhile, the position fields are left as that press set them, so the next run lists the
    window (the mail this run kept is still stored)."""
    cur = await conn.execute(
        "UPDATE mail_accounts SET"
        " pending_ids = CASE WHEN same THEN %(left)s ELSE pending_ids END,"
        " backfill_ids = CASE WHEN same THEN %(backfill)s ELSE backfill_ids END,"
        " backfill_total = CASE WHEN NOT same THEN backfill_total"
        "  WHEN cardinality(%(backfill)s::text[]) = 0 THEN NULL"
        "  ELSE coalesce(%(listed)s::int, backfill_total) END,"
        " pending_history_id = CASE WHEN NOT same THEN pending_history_id"
        "  WHEN %(done)s THEN NULL ELSE %(next)s END,"
        " history_id = CASE WHEN same AND (%(done)s OR %(listed)s::int IS NOT NULL)"
        "  THEN %(next)s ELSE history_id END,"
        " last_sync_at = CASE WHEN %(finished)s THEN now() ELSE last_sync_at END,"
        " last_run = %(run)s,"
        " skip_streak = CASE WHEN %(skipped)s > 0 THEN skip_streak + 1"
        "  WHEN %(finished)s THEN 0 ELSE skip_streak END"
        " FROM (SELECT history_id IS NOT DISTINCT FROM %(started)s AS same"
        "  FROM mail_accounts WHERE workspace_id = %(ws)s AND user_id = %(user)s FOR UPDATE) AS was"
        " WHERE workspace_id = %(ws)s AND user_id = %(user)s RETURNING skip_streak",
        {
            "started": started,
            "left": left,
            "done": not left,
            "next": next_history_id or None,
            "finished": finished,
            "listed": listed,
            "backfill": backfill,
            "run": Jsonb(run),
            "skipped": run.get("skipped", 0),
            "ws": who.workspace_id,
            "user": who.user_id,
        },
    )
    row = await cur.fetchone()
    return int(row[0]) if row else 0


async def known(conn: AsyncConnection, who: Scope, provider_ids: list[str]) -> set[str]:
    cur = await conn.execute(
        "SELECT provider_id FROM mail_messages WHERE workspace_id = %s AND provider_id = ANY(%s)",
        (who.workspace_id, provider_ids),
    )
    return {row[0] for row in await cur.fetchall()}


async def known_contacts(conn: AsyncConnection, who: Scope) -> tuple[set[str], set[str]]:
    """The threads of the person's kept job mail, and their job contacts: every address that
    sent them job mail or got job mail from them, and the domain of each company they applied to
    (signals.known_sender reads a bare domain as that company)."""
    scope = {"ws": who.workspace_id, "user": who.user_id}
    cur = await conn.execute(
        "SELECT thread_id, from_address FROM mail_messages"
        " WHERE workspace_id = %(ws)s AND user_id = %(user)s"
        " UNION SELECT NULL, sender_email FROM mail_job_sources"
        " WHERE workspace_id = %(ws)s AND user_id = %(user)s"
        " UNION SELECT NULL, c.domain FROM applications a JOIN jobs j ON j.id = a.job_id"
        " JOIN companies c ON c.id = j.company_id"
        " WHERE a.workspace_id = %(ws)s AND a.user_id = %(user)s",
        scope,
    )
    rows = await cur.fetchall()
    return {r[0] for r in rows if r[0]}, {r[1] for r in rows if r[1]}


async def thread_application(conn: AsyncConnection, who: Scope, thread_id: str) -> UUID | None:
    """The application an earlier mail of this thread is linked to, if any."""
    cur = await conn.execute(
        "SELECT application_id FROM mail_messages WHERE workspace_id = %s AND user_id = %s"
        " AND thread_id = %s AND application_id IS NOT NULL ORDER BY received_at DESC LIMIT 1",
        (who.workspace_id, who.user_id, thread_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def candidates(conn: AsyncConnection, who: Scope) -> list[Candidate]:
    """The mail owner's own applications that moved in the last 90 days (never another
    member's), with what a mail about them could name: the job title, the company, its domain,
    the vendors who mailed the job."""
    cur = await conn.execute(
        "SELECT a.id, j.title, coalesce(c.name, f.facts->'company_as_given'->>'value'), c.domain,"
        " coalesce((SELECT array_agg(DISTINCT s.sender_email) FROM mail_job_sources s"
        "  WHERE s.job_id = j.id AND s.sender_email IS NOT NULL), '{}')"
        " FROM applications a JOIN jobs j ON j.id = a.job_id"
        " LEFT JOIN companies c ON c.id = j.company_id LEFT JOIN job_facts f ON f.job_id = j.id"
        " WHERE a.workspace_id = %s AND a.user_id = %s"
        " AND a.stage_changed_at > now() - interval '90 days'",
        (who.workspace_id, who.user_id),
    )
    return [
        Candidate(r[0], r[1], r[2], r[3], tuple(a.lower() for a in r[4]))
        for r in await cur.fetchall()
    ]


async def keep(
    conn: AsyncConnection,
    kek: Kek,
    who: Scope,
    mail: Fetched,
    jobs: list[MailJob],
    signals: Signals,
    application_id: UUID | None,
) -> UUID | None:
    """Stores one job mail and links it to its merged jobs; returns its id, or None when it was
    kept before. Only a vendor requirement keeps mail text (body and snippet, sealed); mail the
    person sent never does. For sent mail, from_address is who it went to."""
    dek = await crypto.data_key(conn, kek, who.user_id)
    row_id = uuid7()
    kind = jobs[0].kind if jobs else None
    # Only a vendor requirement keeps its text (the job's description); any other mail is read
    # again from Gmail when the person opens it.
    vendor = kind == "vendor_requirement"
    body = mailrules.visible_text(mail.rules) if vendor else ""
    _, address = sender_of(mail.message.sender)
    cur = await conn.execute(
        "INSERT INTO mail_messages (id, workspace_id, user_id, provider_id, thread_id,"
        " from_address, subject, received_at, kind, snippet_enc, body_enc, category, reason,"
        " sender_flags, document_item, application_id, direction, triage)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (workspace_id, user_id, provider_id) DO NOTHING RETURNING id",
        (
            row_id,
            who.workspace_id,
            who.user_id,
            mail.provider_id,
            mail.thread_id,
            address[:320],
            " ".join(mail.message.subject.split())[:300],
            mail.message.date,
            kind,
            _seal(dek, mail.snippet, who, row_id, "snippet_enc") if vendor else None,
            _seal(dek, body, who, row_id, "body_enc") if body else None,
            signals.category,
            signals.reason,
            list(signals.sender_flags),
            signals.document_item,
            application_id,
            "sent" if mail.sent else "received",
            Jsonb(triage.stored(mail.rules)),
        ),
    )
    if await cur.fetchone() is None:
        return None
    for job in jobs:
        job_id = await _job(conn, who, job)
        await conn.execute(
            "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id, kind,"
            " sender_name, sender_email, arrived_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            (
                job_id,
                mail.provider_id,
                who.workspace_id,
                who.user_id,
                job.kind,
                (job.vendor_name or job.source)[:120],
                (job.vendor_email or address)[:320],
                job.arrived_at,
            ),
        )
    return row_id


async def auto_move(conn: AsyncConnection, user_id: UUID) -> bool:
    """The person's "move stages automatically when sure"; off until they turn it on."""
    cur = await conn.execute(
        "SELECT coalesce((settings->>'mail_auto_move')::boolean, false) FROM users WHERE id = %s",
        (user_id,),
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def confirmed_rejections(conn: AsyncConnection, who: Scope) -> int:
    """Rejection suggestions the person confirmed since they last undid a rejection CareerOS
    made on its own or said a rejection suggestion was not one."""
    # shortcut: a suggestion is deleted with its mail after 90 days, so old "yes" answers stop
    # counting and rejections ask again; keep a lasting count on the person if that annoys.
    cur = await conn.execute(
        "SELECT count(*) FROM mail_suggestions WHERE workspace_id = %(ws)s AND user_id = %(user)s"
        " AND kind = 'stage' AND proposed_stage = 'rejected' AND status = 'confirmed'"
        " AND decided_at > coalesce(greatest((SELECT max(e.at) FROM application_events e"
        "  JOIN applications a ON a.workspace_id = e.workspace_id AND a.id = e.application_id"
        "  WHERE a.workspace_id = %(ws)s AND a.user_id = %(user)s AND e.type = 'stage_changed'"
        "  AND e.from_stage = 'rejected' AND e.data ? 'undo_of'),"
        " (SELECT max(decided_at) FROM mail_suggestions WHERE workspace_id = %(ws)s"
        "  AND user_id = %(user)s AND kind = 'stage' AND proposed_stage = 'rejected'"
        "  AND status = 'dismissed')), '-infinity')",
        {"ws": who.workspace_id, "user": who.user_id},
    )
    row = await cur.fetchone()
    return row[0] if row else 0


async def unsure(
    conn: AsyncConnection, who: Scope, application_id: UUID, thread_id: str, mail_id: UUID
) -> bool:
    """The application has a stage move still waiting for the person, or an earlier mail of the
    thread is an interview (its move or round, confirmed or not)."""
    cur = await conn.execute(
        "SELECT EXISTS (SELECT 1 FROM mail_suggestions WHERE workspace_id = %(ws)s"
        "  AND user_id = %(user)s AND application_id = %(app)s AND kind = 'stage'"
        "  AND status = 'proposed')"
        " OR EXISTS (SELECT 1 FROM mail_messages WHERE workspace_id = %(ws)s"
        "  AND user_id = %(user)s AND thread_id = %(thread)s AND id <> %(mail)s"
        "  AND category = 'interview')",
        {
            "ws": who.workspace_id,
            "user": who.user_id,
            "app": application_id,
            "thread": thread_id,
            "mail": mail_id,
        },
    )
    row = await cur.fetchone()
    return bool(row and row[0])


async def application_stage(
    conn: AsyncConnection, workspace_id: UUID, application_id: UUID
) -> str | None:
    cur = await conn.execute(
        "SELECT stage FROM applications WHERE workspace_id = %s AND id = %s",
        (workspace_id, application_id),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def add_suggestion(conn: AsyncConnection, who: Scope, values: dict[str, Any]) -> None:
    """values: id, mail_id, kind, and application_id, proposed_stage, round_enc as the kind
    needs. The same suggestion twice is one."""
    await conn.execute(
        "INSERT INTO mail_suggestions (id, workspace_id, user_id, mail_id, application_id, kind,"
        " proposed_stage, round_enc) VALUES (%(id)s, %(ws)s, %(user)s, %(mail_id)s,"
        " %(application_id)s, %(kind)s, %(proposed_stage)s, %(round_enc)s)"
        " ON CONFLICT DO NOTHING",
        {
            "application_id": None,
            "proposed_stage": None,
            "round_enc": None,
            **values,
            "ws": who.workspace_id,
            "user": who.user_id,
        },
    )


async def delete_data(conn: AsyncConnection, who: Scope) -> None:
    """The person's kept mail (its suggestions go with it) and their mail jobs; a job someone
    saved or applied to stays, and so does a job another member's mail also sent."""
    await conn.execute(
        "DELETE FROM mail_messages WHERE workspace_id = %s AND user_id = %s",
        (who.workspace_id, who.user_id),
    )
    cur = await conn.execute(
        "DELETE FROM mail_job_sources WHERE workspace_id = %s AND user_id = %s RETURNING job_id",
        (who.workspace_id, who.user_id),
    )
    job_ids = list({row[0] for row in await cur.fetchall()})
    await conn.execute(
        "DELETE FROM jobs j WHERE j.id = ANY(%s) AND j.owner_workspace_id = %s AND j.source = %s"
        " AND NOT EXISTS (SELECT 1 FROM mail_job_sources s WHERE s.job_id = j.id)"
        " AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id)",
        (job_ids, who.workspace_id, MAIL_SOURCE),
    )


async def counts(conn: AsyncConnection, who: Scope) -> tuple[int, int, int]:
    """Kept mails, jobs from mail, and kept mails the rules could not sort (a job site's alert
    is sorted by its kind, so it does not count there)."""
    cur = await conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE coalesce(category, 'unknown') = 'unknown'"
        "  AND kind IS DISTINCT FROM 'job_alert'),"
        " (SELECT count(DISTINCT job_id) FROM mail_job_sources"
        "  WHERE workspace_id = %(ws)s AND user_id = %(user)s)"
        " FROM mail_messages WHERE workspace_id = %(ws)s AND user_id = %(user)s",
        {"ws": who.workspace_id, "user": who.user_id},
    )
    row = await cur.fetchone()
    return (int(row[0]), int(row[2]), int(row[1])) if row else (0, 0, 0)


async def _job(conn: AsyncConnection, who: Scope, job: MailJob) -> UUID:
    """One job per requirement key (vendor mail) or board link (alerts) per workspace."""
    key = job.job.source_job_id
    found = await jobs_repo.captured_job(conn, who.workspace_id, key, MAIL_SOURCE)
    if found is not None:
        if job.kind == "job_alert" and job.arrived_at >= datetime.now(UTC) - OLD_MAIL_JOB:
            # Read oldest first, so an old alert may have closed this job by age (no page read:
            # page_tries 0); a recent alert for the same link shows it is live, so reopen it.
            await conn.execute(
                "UPDATE jobs SET status = 'active', page_state = NULL, page_next_at = NULL"
                " WHERE id = %s AND owner_workspace_id = %s AND source = %s"
                " AND status = 'expired' AND page_state = 'gone' AND page_tries = 0",
                (found, who.workspace_id, MAIL_SOURCE),
            )
        return found
    facts = dict(job.facts)
    if job.company:
        facts["company_as_given"] = {
            "value": job.company,
            "quote": job.company,
            "source": "source_field",
            "confidence": 1.0,
        }
    raw: dict[str, Any] = {"kind": job.kind, "board": job.source, "alert_only": job.alert_only}
    # shortcut: the first mail's keys only; a later vendor's "Req ID" is not added (the app role
    # cannot update jobs). Add an update path if copies are missed.
    if job.opening_keys:
        raw["opening_keys"] = list(job.opening_keys)
    # The mail's own text stays sealed in mail_messages; the job keeps only the fields read from it.
    posting = replace(job.job, text=_summary(job), posted_at=job.arrived_at)
    job_id = await jobs_repo.add_private_job(
        conn, who.workspace_id, who.user_id, posting, facts, raw, source=MAIL_SOURCE
    )
    if job.kind == "job_alert" and job.arrived_at < datetime.now(UTC) - OLD_MAIL_JOB:
        # A board listing from an old alert is stale: close it and never read its page.
        await set_alert_page(conn, who.workspace_id, job_id, "gone", 0, None)
    return job_id


def _summary(job: MailJob) -> str:
    lines = [
        f"{label}: {value}"
        for label, value in (
            ("Client", job.company if job.kind == "vendor_requirement" else None),
            ("Location", ", ".join(job.job.locations)),
            ("Rate", job.pay_text),
            ("Duration", job.duration),
            ("Visa", job.visa),
            ("Sent by", job.vendor_name),
        )
        if value
    ]
    return "\n".join(lines)


def _seal(dek: bytes, text: str, who: Scope, row_id: UUID, column: str) -> bytes:
    return seal(dek, text, who, "mail_messages", column, row_id)


# last_contact_at: the newest kept mail either way with the same address.
_MAIL = (
    "SELECT id, received_at, from_address, subject, coalesce(category, 'unknown') AS category,"
    " reason, kind, sender_flags, document_item, application_id, direction, triage, triage_fine,"
    " (SELECT max(c.received_at) FROM mail_messages c"
    "  WHERE c.workspace_id = mail_messages.workspace_id AND c.user_id = mail_messages.user_id"
    "  AND c.from_address = mail_messages.from_address) AS last_contact_at,"
    # The facts the vendor reader saved on the job this requirement mail made (same key = same
    # requirement, pay included); none when the mail made more than one, rather than half.
    " (SELECT f.facts FROM mail_job_sources s JOIN job_facts f ON f.job_id = s.job_id"
    "  WHERE s.workspace_id = mail_messages.workspace_id AND s.user_id = mail_messages.user_id"
    "  AND s.provider_id = mail_messages.provider_id AND s.kind = 'vendor_requirement'"
    "  AND NOT EXISTS (SELECT 1 FROM mail_job_sources o WHERE o.workspace_id = s.workspace_id"
    "   AND o.user_id = s.user_id AND o.provider_id = s.provider_id"
    "   AND o.kind = 'vendor_requirement' AND o.job_id <> s.job_id)"
    "  LIMIT 1) AS vendor_facts"
)


async def page(
    conn: AsyncConnection,
    who: Scope,
    category: str | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
    include_muted: bool = False,
) -> list[dict[str, Any]]:
    """Newest first. Mail from a vendor the person said No to is left out unless asked for."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MAIL + " FROM mail_messages WHERE workspace_id = %(ws)s AND user_id = %(user)s"
            f" AND (%(muted)s OR NOT {MUTED_MAIL})"
            " AND (%(category)s::text IS NULL OR coalesce(category, 'unknown') = %(category)s)"
            " AND (%(at)s::timestamptz IS NULL OR (received_at, id) < (%(at)s, %(id)s))"
            " ORDER BY received_at DESC, id DESC LIMIT %(limit)s",
            {
                "ws": who.workspace_id,
                "user": who.user_id,
                "category": category,
                "muted": include_muted,
                "at": after[0] if after else None,
                "id": after[1] if after else None,
                "limit": limit,
            },
        )
        return await cur.fetchall()


async def one(conn: AsyncConnection, who: Scope, mail_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MAIL + ", provider_id, body_enc FROM mail_messages"
            " WHERE workspace_id = %s AND user_id = %s AND id = %s",
            (who.workspace_id, who.user_id, mail_id),
        )
        return await cur.fetchone()


async def reply_job(
    conn: AsyncConnection, who: Scope, provider_id: str, application_id: UUID | None
) -> dict[str, Any] | None:
    """The job a mail is about: its application's job, else the job its vendor mail sent."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT j.id, j.title,"
            " coalesce(c.name, f.facts->'company_as_given'->>'value') AS company,"
            " f.facts FROM jobs j LEFT JOIN companies c ON c.id = j.company_id"
            " LEFT JOIN job_facts f ON f.job_id = j.id WHERE j.id = coalesce("
            " (SELECT job_id FROM applications WHERE workspace_id = %s AND id = %s),"
            " (SELECT job_id FROM mail_job_sources WHERE workspace_id = %s AND user_id = %s"
            "  AND provider_id = %s ORDER BY job_id LIMIT 1))",
            (who.workspace_id, application_id, who.workspace_id, who.user_id, provider_id),
        )
        return await cur.fetchone()


async def category_counts(conn: AsyncConnection, who: Scope) -> dict[str, int]:
    cur = await conn.execute(
        "SELECT coalesce(category, 'unknown'), count(*) FROM mail_messages"
        " WHERE workspace_id = %s AND user_id = %s GROUP BY 1",
        (who.workspace_id, who.user_id),
    )
    return {row[0]: int(row[1]) for row in await cur.fetchall()}


_SUGGESTION = (
    "SELECT id, mail_id, application_id, kind, proposed_stage, round_enc, status"
    " FROM mail_suggestions"
)


async def open_suggestions(
    conn: AsyncConnection, who: Scope, mail_ids: list[UUID]
) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SUGGESTION + " WHERE workspace_id = %s AND user_id = %s AND mail_id = ANY(%s)"
            " AND status = 'proposed' ORDER BY created_at, id",
            (who.workspace_id, who.user_id, mail_ids),
        )
        return await cur.fetchall()


async def suggestion(
    conn: AsyncConnection, who: Scope, suggestion_id: UUID
) -> dict[str, Any] | None:
    """Locked until the transaction ends, so a double click decides once."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _SUGGESTION + " WHERE workspace_id = %s AND user_id = %s AND id = %s FOR UPDATE",
            (who.workspace_id, who.user_id, suggestion_id),
        )
        return await cur.fetchone()


async def decide(conn: AsyncConnection, who: Scope, suggestion_id: UUID, status: str) -> None:
    await conn.execute(
        "UPDATE mail_suggestions SET status = %s, decided_at = now()"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s AND status = 'proposed'",
        (status, who.workspace_id, who.user_id, suggestion_id),
    )


# A move a mail of this person made on its own, still undoable: at most 30 days old and still
# its application's last move (an undo or any later move ends it).
_MOVE = (
    "SELECT e.id AS event_id, e.application_id, e.from_stage, e.to_stage, e.at, m.id AS mail_id"
    " FROM mail_messages m JOIN application_events e ON e.workspace_id = m.workspace_id"
    " AND e.application_id = m.application_id AND (e.data->>'mail_id')::uuid = m.id"
    " WHERE m.workspace_id = %(ws)s AND m.user_id = %(user)s AND e.actor = 'system'"
    " AND e.type = 'stage_changed' AND e.at > now() - interval '30 days'"
    " AND NOT EXISTS (SELECT 1 FROM application_events l WHERE l.workspace_id = e.workspace_id"
    "  AND l.application_id = e.application_id AND l.type = 'stage_changed'"
    "  AND (l.at, l.id) > (e.at, e.id))"
)


async def moves(conn: AsyncConnection, who: Scope, mail_ids: list[UUID]) -> list[dict[str, Any]]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MOVE + " AND m.id = ANY(%(mails)s)",
            {"ws": who.workspace_id, "user": who.user_id, "mails": mail_ids},
        )
        return await cur.fetchall()


async def move(conn: AsyncConnection, who: Scope, event_id: UUID) -> dict[str, Any] | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            _MOVE + " AND e.id = %(event)s",
            {"ws": who.workspace_id, "user": who.user_id, "event": event_id},
        )
        return await cur.fetchone()


async def set_fine(conn: AsyncConnection, who: Scope, mail_id: UUID, fine: bool) -> None:
    await conn.execute(
        "UPDATE mail_messages SET triage_fine = %s"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (fine, who.workspace_id, who.user_id, mail_id),
    )


async def link(
    conn: AsyncConnection, who: Scope, mail_id: UUID, application_id: UUID | None
) -> None:
    """Links the mail (None unlinks it), and dismisses its "is it about this application?"
    questions and any move suggested for another application."""
    await conn.execute(
        "UPDATE mail_messages SET application_id = %s"
        " WHERE workspace_id = %s AND user_id = %s AND id = %s",
        (application_id, who.workspace_id, who.user_id, mail_id),
    )
    await conn.execute(
        "UPDATE mail_suggestions SET status = 'dismissed', decided_at = now()"
        " WHERE workspace_id = %s AND user_id = %s AND mail_id = %s AND status = 'proposed'"
        " AND (kind = 'link' OR (kind = 'stage' AND application_id IS DISTINCT FROM %s))",
        (who.workspace_id, who.user_id, mail_id, application_id),
    )


def seal(dek: bytes, text: str, who: Scope, table: str, column: str, row_id: UUID) -> bytes:
    return crypto.seal(dek, text.encode(), _bound(who, table, column, row_id))


def unseal(dek: bytes, sealed: bytes, who: Scope, table: str, column: str, row_id: UUID) -> str:
    return crypto.unseal(dek, sealed, _bound(who, table, column, row_id)).decode()


def _bound(who: Scope, table: str, column: str, row_id: UUID) -> bytes:
    return crypto.bound_to(table, column, who.workspace_id, who.user_id, row_id)


@dataclass(frozen=True)
class AlertPage:
    """An alert job whose board page is due to be read."""

    id: UUID
    key: str
    url: str
    title: str
    tries: int
    facts: dict[str, Any]


async def due_alert_pages(conn: AsyncConnection, workspace_id: UUID, limit: int) -> list[AlertPage]:
    """Never read, or due again after a failure; oldest first."""
    cur = await conn.execute(
        "SELECT j.id, j.source_job_id, j.url, j.title, j.page_tries, coalesce(f.facts, '{}')"
        " FROM jobs j LEFT JOIN job_facts f ON f.job_id = j.id"
        " WHERE j.owner_workspace_id = %s AND j.source = %s"
        " AND EXISTS (SELECT 1 FROM mail_job_sources s WHERE s.job_id = j.id"
        "  AND s.kind = 'job_alert')"
        " AND ((j.page_state IS NULL AND j.page_next_at IS NULL) OR j.page_next_at <= now())"
        " ORDER BY j.first_seen_at, j.id LIMIT %s",
        (workspace_id, MAIL_SOURCE, limit),
    )
    return [AlertPage(*row) for row in await cur.fetchall()]


async def set_alert_page(
    conn: AsyncConnection,
    workspace_id: UUID,
    job_id: UUID,
    state: str,
    tries: int,
    next_at: datetime | None,
) -> None:
    """next_at None: never asked again. A page that is gone closes its job."""
    await conn.execute(
        "UPDATE jobs SET page_state = %s, page_tries = %s, page_next_at = %s,"
        " status = CASE WHEN %s = 'gone' THEN 'expired' ELSE status END"
        " WHERE id = %s AND owner_workspace_id = %s AND source = %s",
        (state, tries, next_at, state, job_id, workspace_id, MAIL_SOURCE),
    )


async def rest_alert_host(
    conn: AsyncConnection, workspace_id: UUID, host: str, until: datetime
) -> None:
    """No page of this host is asked for before `until`; read and given-up jobs stay as they are."""
    await conn.execute(
        "UPDATE jobs SET page_next_at = %s"
        " WHERE owner_workspace_id = %s AND source = %s AND split_part(url, '/', 3) = %s"
        " AND (page_state IS NULL OR page_next_at IS NOT NULL)"
        " AND (page_next_at IS NULL OR page_next_at < %s)",
        (until, workspace_id, MAIL_SOURCE, host, until),
    )

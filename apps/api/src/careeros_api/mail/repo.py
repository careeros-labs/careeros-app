"""SQL for mail sync. Everything runs as careeros_app inside one person's workspace scope."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from careeros_api.jobs import repo as jobs_repo
from careeros_api.mail.reader import Fetched
from careeros_api.mailjobs import MailJob
from careeros_api.mailjobs.message import sender_of
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek

MAIL_SOURCE = "mail"


@dataclass(frozen=True)
class Account:
    id: UUID
    refresh_token: str = field(repr=False)
    history_id: str | None
    pending_ids: list[str]  # still to read, oldest first
    pending_history_id: str | None  # where history_id moves once none are left


@dataclass(frozen=True)
class Scope:
    workspace_id: UUID
    user_id: UUID


async def account(conn: AsyncConnection, kek: Kek, who: Scope) -> Account | None:
    """The mailbox to sync, or None when there is none, it is paused, it needs a reconnect, or its
    token can no longer be opened (then it is marked as needing a reconnect)."""
    cur = await conn.execute(
        "SELECT id, token_enc, history_id, pending_ids, pending_history_id FROM mail_accounts"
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
    return Account(row[0], token, row[2], list(row[3]), row[4])


async def needs_reconnect(conn: AsyncConnection, who: Scope, run: dict[str, Any]) -> None:
    await conn.execute(
        "UPDATE mail_accounts SET needs_reconnect = true, last_run = %s"
        " WHERE workspace_id = %s AND user_id = %s",
        (Jsonb(run), who.workspace_id, who.user_id),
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
) -> int:
    """Saves what is left to read; history_id moves only when nothing is left. A run that Gmail
    stopped (finished=False) keeps last_sync_at as it was. Returns the skip streak: +1 when the run
    left a mail out, 0 after a clean finished run, unchanged when it stopped without leaving any
    out."""
    cur = await conn.execute(
        "UPDATE mail_accounts SET pending_ids = %(left)s,"
        " pending_history_id = CASE WHEN %(done)s THEN NULL ELSE %(next)s END,"
        " history_id = CASE WHEN %(done)s THEN %(next)s ELSE history_id END,"
        " last_sync_at = CASE WHEN %(finished)s THEN now() ELSE last_sync_at END,"
        " last_run = %(run)s,"
        " skip_streak = CASE WHEN %(skipped)s > 0 THEN skip_streak + 1"
        "  WHEN %(finished)s THEN 0 ELSE skip_streak END"
        " WHERE workspace_id = %(ws)s AND user_id = %(user)s RETURNING skip_streak",
        {
            "left": left,
            "done": not left,
            "next": next_history_id or None,
            "finished": finished,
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


async def keep(
    conn: AsyncConnection, kek: Kek, who: Scope, mail: Fetched, jobs: list[MailJob]
) -> None:
    """Stores one job mail (body and snippet sealed) and links it to its merged jobs."""
    dek = await crypto.data_key(conn, kek, who.user_id)
    row_id = uuid7()
    kind = jobs[0].kind
    # A vendor requirement's text is the job's description; an alert's jobs are its links.
    body = mail.body if kind == "vendor_requirement" else ""
    _, address = sender_of(mail.message.sender)
    cur = await conn.execute(
        "INSERT INTO mail_messages (id, workspace_id, user_id, provider_id, thread_id,"
        " from_address, subject, received_at, kind, snippet_enc, body_enc)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (workspace_id, provider_id) DO NOTHING RETURNING id",
        (
            row_id,
            who.workspace_id,
            who.user_id,
            mail.provider_id,
            mail.thread_id,
            address[:320],
            " ".join(mail.message.subject.split())[:300],
            jobs[0].arrived_at,
            kind,
            _seal(dek, mail.snippet, who, row_id, "snippet_enc"),
            _seal(dek, body, who, row_id, "body_enc") if body else None,
        ),
    )
    if await cur.fetchone() is None:
        return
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


async def delete_data(conn: AsyncConnection, who: Scope) -> None:
    """The person's kept mail and their mail jobs; a job someone saved or applied to stays, and so
    does a job another member's mail also sent."""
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


async def counts(conn: AsyncConnection, who: Scope) -> tuple[int, int]:
    cur = await conn.execute(
        "SELECT (SELECT count(*) FROM mail_messages WHERE workspace_id = %s AND user_id = %s),"
        " (SELECT count(DISTINCT job_id) FROM mail_job_sources"
        "  WHERE workspace_id = %s AND user_id = %s)",
        (who.workspace_id, who.user_id, who.workspace_id, who.user_id),
    )
    row = await cur.fetchone()
    return (int(row[0]), int(row[1])) if row else (0, 0)


async def _job(conn: AsyncConnection, who: Scope, job: MailJob) -> UUID:
    """One job per requirement key (vendor mail) or board link (alerts) per workspace."""
    key = job.job.source_job_id
    found = await jobs_repo.captured_job(conn, who.workspace_id, key, MAIL_SOURCE)
    if found is not None:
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
    # The mail's own text stays sealed in mail_messages; the job keeps only the fields read from it.
    posting = replace(job.job, text=_summary(job), posted_at=job.arrived_at)
    return await jobs_repo.add_private_job(
        conn, who.workspace_id, posting, facts, raw, source=MAIL_SOURCE
    )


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
    bound = crypto.bound_to("mail_messages", column, who.workspace_id, who.user_id, row_id)
    return crypto.seal(dek, text.encode(), bound)

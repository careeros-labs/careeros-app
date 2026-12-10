"""Daily or weekly alert emails for saved searches, and one-click unsubscribe.

The scheduler queues one digest task per person with a due alert. The task finds jobs first seen
since that alert's last email, sends one plain-text email, and marks the alerts sent. Every email
carries a one-click unsubscribe address (RFC 8058) that works without signing in.
"""

import hashlib
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import email_of
from careeros_api.jobs.repo import JobFilters, search_jobs
from careeros_api.jobs.saved import repo
from careeros_api.jobs.saved.schemas import SearchFilters
from careeros_api.platform import legal_log
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import Email, Mailer
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import task_tx

TASK_KIND = "alerts.digest"
# push(workspace_id, user_id): a plain "Open CareerOS" web push; None = push is off.
Push = Callable[[UUID, UUID], Awaitable[int]]
JOBS_PER_SEARCH = 10
logger = logging.getLogger(__name__)


class LeaseLostError(Exception):
    """Another worker took this digest over; it sends the email, so this one must not."""


@dataclass(frozen=True)
class Section:
    name: str
    jobs: list[dict[str, Any]]  # id, title, company_name; at most JOBS_PER_SEARCH
    more: int  # how many more matched than are listed


async def enqueue_due_digests(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> int:
    """One task per person with a due alert; the queue's (kind, key) rule stops doubles while a
    digest is waiting or running, and marking alerts sent stops them afterwards."""
    async with app_pool.connection() as conn:
        due = await repo.digests_due(conn)
    queued = 0
    async with queue_pool.connection() as conn:
        for workspace_id, user_id in due:
            task = NewTask(TASK_KIND, f"digest:{workspace_id}:{user_id}", {}, workspace_id, user_id)
            queued += await queue.enqueue(conn, task) is not None
    return queued


def make_send_digest(
    app_pool: AsyncConnectionPool,
    mailer: Mailer,
    public_url: str,
    api_url: str,
    push: Push | None = None,
) -> Callable[[Task], Awaitable[None]]:
    async def send_digest(task: Task) -> None:
        if task.workspace_id is None or task.user_id is None:
            return
        async with task_tx(app_pool, task) as conn:
            alerts = await repo.due_alerts(conn, task.workspace_id, task.user_id)
            sections = []
            urgent = False
            for alert in alerts:
                filters = _job_filters(SearchFilters.model_validate(alert["filters"]), alert)
                rows, total = await search_jobs(conn, filters, None, JOBS_PER_SEARCH)
                if rows:
                    sections.append(Section(alert["name"], rows, total - len(rows)))
                    urgent = urgent or alert["fast_lane"]
            email = None
            if sections:
                token = secrets.token_urlsafe(32)
                await repo.add_unsubscribe_token(
                    conn, task.workspace_id, task.user_id, hashlib.sha256(token.encode()).digest()
                )
                to = await email_of(conn, task.user_id)
                email = to and digest_email(to, sections, token, public_url, api_url)
            await repo.mark_sent(conn, task.workspace_id, [a["id"] for a in alerts])
            if (email or urgent) and not await queue.lease_is_current(conn, task):
                raise LeaseLostError
        # The only caller of web push today: new jobs for the person's one Fast lane search
        # (book: push for new jobs only for Fast lane, inside the one-a-day urgent cap). When the
        # notifications branch's bell lands, its urgent items become the source instead. When the
        # email below fails, the retry runs this again; the one-a-day cap stops a second push.
        if urgent and push is not None:
            await _push_safely(push, task.workspace_id, task.user_id)
        if not email:
            return
        # No transaction is open while we wait on the mail server, and the wait runs in a
        # thread, so the worker's lease renewals and other tasks keep going.
        try:
            await anyio.to_thread.run_sync(mailer.send, email)
        except Exception:
            # Not sent: put the alerts back as they were so the retry finds the same jobs. The
            # token row stays; it was never mailed, so nobody holds it.
            async with task_tx(app_pool, task) as conn:
                await repo.restore_sent(
                    conn, task.workspace_id, [(a["id"], a["last_sent_at"]) for a in alerts]
                )
            raise

    return send_digest


async def _push_safely(push: Push, workspace_id: UUID, user_id: UUID) -> None:
    """The alerts are already marked sent, so a push problem must never stop the email."""
    try:
        await push(workspace_id, user_id)
    except Exception as exc:
        logger.warning("alerts.push_failed", extra={"error": type(exc).__name__})


def digest_email(
    to: str, sections: list[Section], token: str, public_url: str, api_url: str
) -> Email:
    """Plain text only. Job titles come from outside, but plain text cannot run anything."""
    count = sum(len(s.jobs) + s.more for s in sections)
    lines = []
    for section in sections:
        lines.append(f"{section.name}: {len(section.jobs) + section.more} new")
        for job in section.jobs:
            company = f" at {job['company_name']}" if job.get("company_name") else ""
            lines.append(f"- {job['title']}{company}\n  {public_url}/jobs/{job['id']}")
        if section.more:
            lines.append(f"  and {section.more} more in CareerOS")
        lines.append("")
    lines += [
        "You get this email because alerts are on for these saved searches.",
        f"Stop these emails: {public_url}/unsubscribe#token={token}",
    ]
    return Email(
        to=to,
        subject=f"{count} new job{'s' if count != 1 else ''} for your saved searches",
        body="\n".join(lines),
        headers=(
            ("List-Unsubscribe", f"<{api_url}/api/v1/notifications/unsubscribe?token={token}>"),
            ("List-Unsubscribe-Post", "List-Unsubscribe=One-Click"),
        ),
    )


async def unsubscribe(pool: AsyncConnectionPool, token: str) -> None:
    """Turns off every alert of the token's owner. Unknown, old or repeated tokens do nothing and
    say nothing, so the answer never tells whether an address is a user."""
    async with pool.connection() as conn:
        owner = await repo.unsubscribe_owner(conn, hashlib.sha256(token.encode()).digest())
    if owner is None:
        return
    workspace_id, user_id = owner
    async with scoped_tx(pool, user_id=user_id, workspace_id=workspace_id) as conn:
        await repo.pause_alerts(conn, workspace_id, user_id)
    await legal_log.record(
        "alerts.unsubscribe",
        "ok",
        actor_id=user_id,
        workspace_id=workspace_id,
        object_type="alerts",
    )


def _job_filters(saved: SearchFilters, alert: dict[str, Any]) -> JobFilters:
    return JobFilters(
        q=saved.q,
        location=saved.location,
        workplace=tuple(saved.workplace),
        employment_type=tuple(saved.employment_type),
        tax_terms=tuple(saved.tax_terms),
        level=tuple(saved.level),
        posted_within_days=saved.posted_within,
        seen_after=alert["since"],
    )

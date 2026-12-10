"""Tailoring and cover letters: start a run (API), do it (worker), and show or change the draft.

The worker reads the resume and the job, asks the writer model for changes (or letter sentences)
that cite resume lines, drops every one the code check or the checker model does not accept, and
stores the rest as a draft. A tailoring's changes are accepted or rejected one by one; a letter is
read and approved whole. Nothing is sent anywhere.
Logs carry IDs and error types only, never resume or job text.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

from fastapi import Request
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.repo import get_job
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AiNotConfiguredError,
    AiPausedError,
    ConflictError,
    NotFoundError,
    UsageLimitReachedError,
)
from careeros_api.platform.worker import queue
from careeros_api.platform.worker.queue import NewTask, Task
from careeros_api.platform.worker.runner import Handler, task_tx
from careeros_api.profile import repo as profile_repo
from careeros_api.profile.service import open_resume_lines
from careeros_api.settings import Settings
from careeros_api.tailor import arrange, drafting, letter, repo
from careeros_api.tailor.ai import AiFailedError, Model
from careeros_api.tailor.drafting import Edit
from careeros_api.tailor.letter import Sentence
from careeros_api.tailor.schemas import (
    ChangeOut,
    CoverLetterIn,
    DocumentLine,
    DocumentOut,
    ProofOut,
    TailorIn,
    TaskError,
    TaskOut,
    TaskStarted,
    UsageItem,
    UsageOut,
)

TASK_KIND = "tailor"
# The second try only closes a run whose worker died (see _tailor), so a run calls the AI at
# most twice: one draft, one check.
MAX_ATTEMPTS = 2
ERRORS = {
    "ai_paused": "AI was paused before this run started, so nothing was changed.",
    "ai_output_invalid": "The AI answer could not be used, so nothing was changed. Try again.",
    "letter_too_long": "The letter came out longer than 250 words twice, so none was saved."
    " Try again.",
    "not_enough_evidence": "Too few sentences of the letter could be checked against your resume,"
    " so none was saved. Add more detail to your resume and try again.",
    "upstream_unavailable": "The AI service did not answer. Try again in a few minutes.",
    "not_found": "The resume or the job is gone.",
    "internal": "Something went wrong on our side, so nothing was changed.",
    "not_started": "Something went wrong on our side before the run started. Try again.",
}
logger = logging.getLogger(__name__)


async def start(
    request: Request, who: Principal, job_id: UUID, body: TailorIn | CoverLetterIn, key: UUID
) -> TaskStarted:
    """One Idempotency-Key = one run; a repeat returns it without counting toward the limit.
    Tailorings and cover letters share one daily count (book api.md §8 names one "tailorings"
    limit, and ai.md §5.1 prices a resume and its letter together)."""
    state = request.app.state
    settings: Settings = state.settings
    if settings.anthropic_api_key is None:
        raise AiNotConfiguredError
    row: dict[str, Any] = {"workspace_id": who.workspace_id, "user_id": who.user_id}
    row |= {"job_id": job_id, "resume_id": body.resume_id, "key": key}
    if isinstance(body, TailorIn):
        row |= {"kind": "tailor", "strength": body.strength}
    else:  # a letter has no strength; the column needs one, and "honest" is the stricter
        row |= {"kind": "cover_letter", "strength": "honest"}
    async with _tx(state.pool, who) as conn:
        # One person's starts wait here for each other: two copies of one click make one run,
        # and the month's count below cannot be passed by two clicks at once.
        lock = f"tailor:{who.user_id}"
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock,))
        found = await repo.run_by_key(conn, who.user_id, key)
        if found is not None:
            return TaskStarted(task_id=found["id"], state=found["state"])
        if (
            await get_job(conn, job_id) is None
            or await profile_repo.resume_text(conn, who.workspace_id, body.resume_id) is None
        ):
            raise NotFoundError
        if await repo.ai_paused(conn, who.user_id):
            raise AiPausedError
        # Counted from the runs themselves, in this locked transaction: a start that fails
        # later rolls back or ends "not_started", so it never uses a slot.
        day, month, next_month = _periods(datetime.now(UTC))
        caps = (
            (month, settings.limit_ai_runs_per_month, next_month),
            (day, settings.limit_tailorings_per_day, day + timedelta(days=1)),
        )
        for since, cap, resets in caps:
            if await repo.runs_since(conn, who.user_id, since) >= cap:
                left = int((resets - datetime.now(UTC)).total_seconds()) + 1
                headers = {"Retry-After": str(left)}
                raise UsageLimitReachedError(headers=headers, resets_at=resets.isoformat())
        run_id = await repo.add_run(conn, row)
        if run_id is None:
            raise ConflictError
    # Queued after the run is saved, so the worker always finds it.
    # shortcut: if this process dies between the two steps the run stays "queued"; a sweep of
    # old queued runs can fix that once there is a scheduler step for tailoring.
    payload = {"run_id": str(run_id)}
    task = NewTask(
        TASK_KIND, f"tailor:{run_id}", payload, who.workspace_id, who.user_id, None, MAX_ATTEMPTS
    )
    try:
        async with state.queue_pool.connection() as queue_conn:
            await queue.enqueue(queue_conn, task)
    except Exception:
        async with _tx(state.pool, who) as conn:
            await repo.end_run(conn, run_id, None, ("not_started", ERRORS["not_started"]))
        raise
    return TaskStarted(task_id=run_id, state="queued")


async def usage(pool: AsyncConnectionPool, settings: Settings, who: Principal) -> UsageOut:
    day, month, next_month = _periods(datetime.now(UTC))
    async with _tx(pool, who) as conn:
        paused = await repo.ai_paused(conn, who.user_id)
        today = await repo.runs_since(conn, who.user_id, day)
        this_month = await repo.runs_since(conn, who.user_id, month)
    tomorrow = day + timedelta(days=1)
    return UsageOut(
        ai_paused=paused,
        items=[
            UsageItem(
                feature="tailor",
                period="day",
                used=today,
                limit=settings.limit_tailorings_per_day,
                resets_at=tomorrow,
            ),
            UsageItem(
                feature="tailor",
                period="month",
                used=this_month,
                limit=settings.limit_ai_runs_per_month,
                resets_at=next_month,
            ),
        ],
    )


async def set_ai_paused(pool: AsyncConnectionPool, who: Principal, paused: bool) -> None:
    async with _tx(pool, who) as conn:
        await repo.set_ai_paused(conn, who.user_id, paused)


def _periods(now: datetime) -> tuple[datetime, datetime, datetime]:
    """The start of today, of this month and of next month, in UTC (the daily limit's day).
    shortcut: UTC for everyone; use the person's time zone once the API stores one."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    return day, month, (month + timedelta(days=32)).replace(day=1)


async def get_task(pool: AsyncConnectionPool, who: Principal, task_id: UUID) -> TaskOut:
    async with _tx(pool, who) as conn:
        run = await repo.get_run(conn, task_id)
    if run is None:
        raise NotFoundError
    error = run["error_code"] and TaskError(code=run["error_code"], message=run["error_message"])
    document = run["document_id"]
    return TaskOut(
        id=run["id"],
        kind=run["kind"],
        state=run["state"],
        progress=run["progress"],
        step=run["step"],
        result=f"/api/v1/documents/{document}" if document else None,
        error=error or None,
        created_at=run["created_at"],
        updated_at=run["updated_at"],
    )


async def get_document(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document_id: UUID
) -> DocumentOut:
    async with _tx(pool, who) as conn:
        return await _document(conn, kek, who.workspace_id, document_id)


async def update_change(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    ids: tuple[UUID, UUID],
    status: str,
    version: int,
) -> DocumentOut:
    """Only a draft changes, and only from the version the person last saw."""
    document_id, change_id = ids
    async with _tx(pool, who) as conn:
        found = await repo.get_document(conn, document_id, lock=True)
        if found is None:
            raise NotFoundError
        if found["status"] != "draft" or found["version"] != version:
            raise ConflictError
        if not await repo.set_change(conn, document_id, change_id, status):
            raise NotFoundError
        await repo.set_document(conn, document_id, "draft")
        return await _document(conn, kek, who.workspace_id, document_id)


async def approve(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document_id: UUID, version: int
) -> DocumentOut:
    """Approves the version the person saw; approving it again changes nothing."""
    async with _tx(pool, who) as conn:
        found = await repo.get_document(conn, document_id, lock=True)
        if found is None:
            raise NotFoundError
        if found["status"] == "sent" or found["version"] != version:
            raise ConflictError
        if found["status"] == "draft":
            await repo.set_document(conn, document_id, "approved")
        return await _document(conn, kek, who.workspace_id, document_id)


def make_run_tailoring(
    app_pool: AsyncConnectionPool, kek: Kek, model: Model, settings: Settings
) -> Handler:
    async def run_tailoring(task: Task) -> None:
        run_id = UUID(task.payload["run_id"])
        try:
            await _tailor(app_pool, kek, model, settings, task, run_id)
        except AiFailedError as exc:
            await _fail(app_pool, task, run_id, exc.code)
        except LookupError:
            await _fail(app_pool, task, run_id, "not_found")
        except Exception as exc:  # a run must end as failed, never stay "running"
            extra = {"run_id": str(run_id), "error": type(exc).__name__}
            logger.warning("tailor.failed", extra=extra)
            await _fail(app_pool, task, run_id, "internal")

    return run_tailoring


async def _tailor(
    app_pool: AsyncConnectionPool,
    kek: Kek,
    model: Model,
    settings: Settings,
    task: Task,
    run_id: UUID,
) -> None:
    if task.workspace_id is None or task.user_id is None:
        raise LookupError
    async with task_tx(app_pool, task) as conn:
        if await repo.ai_paused(conn, task.user_id):
            raise AiFailedError("ai_paused")  # caught by run_tailoring: the run ends as failed
        run = await repo.begin_run(conn, run_id, "Writing the draft")
        if run is None:
            # A worker that died mid-run left it "running". Its AI calls may already be paid
            # for, so this retry does not call the AI again; it only ends the run as failed
            # (the person can start again, which counts as a new run).
            await repo.end_run(conn, run_id, None, ("internal", ERRORS["internal"]))
            return
        job = await get_job(conn, run["job_id"])
        lines = await open_resume_lines(conn, kek, task.workspace_id, run["resume_id"])
    if job is None or lines is None:
        raise LookupError

    async def checking() -> None:
        async with task_tx(app_pool, task) as conn:
            await repo.set_progress(conn, run_id, 60, "Checking every line against your resume")

    edits: list[Edit] = []
    moves: list[arrange.Move] = []
    if run["kind"] == "cover_letter":
        sentences, refused = await _write_letter(model, settings, job, lines, checking)
        stored = json.dumps(
            [
                {"text": s.text.strip(), "proof": [[n, lines[n - 1]] for n in s.evidence]}
                for s in sentences
            ]
        )
    else:
        edits, refused = await _suggest_edits(model, settings, run, job, lines, checking)
        moves = arrange.move_edits(job["raw_text"] or "", job.get("company_name"), lines)
        stored = json.dumps(lines)
    async with task_tx(app_pool, task) as conn:
        document_id = await _save(conn, kek, run, (stored, lines), (edits, moves), refused)
        if not await repo.end_run(conn, run_id, document_id):
            raise ConflictError  # another worker finished it first; roll this copy back


async def _suggest_edits(
    model: Model,
    settings: Settings,
    run: dict[str, Any],
    job: dict[str, Any],
    lines: list[str],
    checking: Callable[[], Awaitable[None]],
) -> tuple[list[Edit], int]:
    draft = drafting.draft_call(
        settings.tailor_draft_model, run["strength"], job["title"], job["raw_text"], lines
    )
    edits, refused = drafting.code_check(drafting.parse_draft(await model.ask(draft)), lines)
    await checking()
    if edits:
        check = drafting.check_call(settings.tailor_check_model, edits, lines)
        edits, more = drafting.apply_verdicts(await model.ask(check), edits)
        refused += more
    edits += drafting.both_ways_edits(f"{job['title']}\n{job['raw_text']}", lines, edits)
    # CO-TLR-01: a summary for this job from the person's own lines, first in the list.
    summary = arrange.summary_edit(job["raw_text"] or "", job.get("company_name"), lines)
    if summary and len(edits) < drafting.MAX_CHANGES:
        edits = [summary, *edits]
    return edits, refused


async def _write_letter(
    model: Model,
    settings: Settings,
    job: dict[str, Any],
    lines: list[str],
    checking: Callable[[], Awaitable[None]],
) -> tuple[list[Sentence], int]:
    """At most 250 words, counted by code (CO-TLR-07): one rewrite when over, then a clear
    failure; a letter with too few checked sentences fails rather than being stored weak."""
    draft = letter.draft_call(settings.tailor_draft_model, job, lines)
    sentences = letter.parse_draft(await model.ask(draft))
    if (count := letter.words(sentences)) > letter.MAX_WORDS:
        sentences = letter.parse_draft(await model.ask(letter.shorter(draft, count)))
        if letter.words(sentences) > letter.MAX_WORDS:
            raise AiFailedError("letter_too_long")
    posting = letter.job_words(job)
    sentences, refused = letter.code_check(sentences, lines, posting)
    await checking()
    if letter.enough(sentences):
        check = letter.check_call(settings.tailor_check_model, sentences, lines, posting)
        sentences, more = drafting.apply_verdicts(await model.ask(check), sentences)
        refused += more
    if not letter.enough(sentences):
        raise AiFailedError("not_enough_evidence")
    return sentences, refused


async def _save(
    conn: AsyncConnection,
    kek: Kek,
    run: dict[str, Any],
    content: tuple[str, list[str]],
    changes: tuple[list[Edit], list[arrange.Move]],
    refused: int,
) -> UUID:
    """content: the document's lines as sealed JSON, and the resume lines the edits refer to;
    changes: the edits, then the moves (a move keeps its own words: before = after)."""
    edits, moves = changes
    ws, owner = run["workspace_id"], run["user_id"]
    stored, lines = content
    is_letter = run["kind"] == "cover_letter"
    dek = await crypto.data_key(conn, kek, owner)
    document_id = uuid7()

    def sealed(table: str, column: str, row_id: UUID, text: str | None) -> bytes | None:
        if text is None:
            return None
        ad = crypto.bound_to(table, column, ws, owner, row_id)
        return crypto.seal(dek, text.encode(), ad)

    await repo.add_document(
        conn,
        {
            "id": document_id,
            "workspace_id": ws,
            "user_id": owner,
            "job_id": run["job_id"],
            "resume_id": run["resume_id"],
            "kind": "cover_letter" if is_letter else "resume",
            "refused_count": refused,
            "lines_enc": sealed("documents", "lines", document_id, stored),
            "prompt_version": letter.PROMPT_VERSION if is_letter else drafting.PROMPT_VERSION,
        },
    )
    rows = []
    for position, e in enumerate(edits):
        change_id = uuid7()
        before = lines[e.line_n - 1] if e.action == "rewrite" else None
        rows.append(
            {
                "id": change_id,
                "workspace_id": ws,
                "user_id": owner,
                "document_id": document_id,
                "position": position,
                "line_n": e.line_n,
                "before_enc": sealed("document_changes", "before", change_id, before),
                "after_enc": sealed("document_changes", "after", change_id, e.text.strip()),
                "reason_enc": sealed("document_changes", "reason", change_id, e.reason.strip()),
                "proof_lines": e.evidence,
                "moved_from": None,
            }
        )
    for position, m in enumerate(moves[: max(0, drafting.MAX_CHANGES - len(edits))], len(edits)):
        change_id = uuid7()
        own = lines[m.moved_from - 1]
        rows.append(
            {
                "id": change_id,
                "workspace_id": ws,
                "user_id": owner,
                "document_id": document_id,
                "position": position,
                "line_n": m.line_n,
                "before_enc": sealed("document_changes", "before", change_id, own),
                "after_enc": sealed("document_changes", "after", change_id, own),
                "reason_enc": sealed("document_changes", "reason", change_id, m.reason),
                "proof_lines": [m.moved_from],
                "moved_from": m.moved_from,
            }
        )
    await repo.add_changes(conn, rows)
    return document_id


async def _fail(app_pool: AsyncConnectionPool, task: Task, run_id: UUID, code: str) -> None:
    async with task_tx(app_pool, task) as conn:
        await repo.end_run(conn, run_id, None, (code, ERRORS[code]))


async def _document(
    conn: AsyncConnection, kek: Kek, workspace_id: UUID, document_id: UUID
) -> DocumentOut:
    found = await repo.get_document(conn, document_id)
    if found is None:
        raise NotFoundError
    owner = found["user_id"]
    dek = await crypto.data_key(conn, kek, owner)

    def opened(table: str, column: str, row_id: UUID, value: bytes | None) -> str | None:
        if value is None:
            return None
        ad = crypto.bound_to(table, column, workspace_id, owner, row_id)
        return crypto.unseal(dek, value, ad).decode()

    stored = json.loads(opened("documents", "lines", document_id, found["lines_enc"]) or "[]")
    if found["kind"] == "cover_letter":
        return _letter_out(found, stored)
    lines: list[str] = stored
    changes = []
    for c in await repo.changes_of(conn, document_id):
        proof = [
            ProofOut(resume_id=found["resume_id"], line_n=n, text=lines[n - 1])
            for n in c["proof_lines"]
        ]
        changes.append(
            ChangeOut(
                id=c["id"],
                line_n=c["line_n"],
                before=opened("document_changes", "before", c["id"], c["before_enc"]),
                after=opened("document_changes", "after", c["id"], c["after_enc"]),
                reason=opened("document_changes", "reason", c["id"], c["reason_enc"]) or "",
                proof=proof,
                status=c["status"],
                moved_from=c["moved_from"],
            )
        )
    return _out(found, _with_accepted(lines, changes), changes)


def _letter_out(found: dict[str, Any], stored: list[dict[str, Any]]) -> DocumentOut:
    """A letter has no changes: each sentence is a line with the resume lines it is based on."""
    lines = [
        DocumentLine(
            n=n,
            text=s["text"],
            proof=[ProofOut(resume_id=found["resume_id"], line_n=m, text=t) for m, t in s["proof"]],
        )
        for n, s in enumerate(stored, 1)
    ]
    return _out(found, lines, [])


def _out(found: dict[str, Any], lines: list[DocumentLine], changes: list[ChangeOut]) -> DocumentOut:
    return DocumentOut(
        id=found["id"],
        kind=found["kind"],
        job_id=found["job_id"],
        resume_id=found["resume_id"],
        status=found["status"],
        version=found["version"],
        fact_check=found["fact_check"],
        refused_changes=found["refused_count"],
        lines=lines,
        changes=changes,
        frozen=found["status"] == "sent",
        sent_to=found["sent_to"],
        sent_at=found["sent_at"],
        created_at=found["created_at"],
    )


def _with_accepted(lines: list[str], changes: list[ChangeOut]) -> list[DocumentLine]:
    """The resume with accepted rewrites in place, accepted additions after their line, and
    accepted moves putting a bullet above another (each line taken out once and put back once)."""
    accepted = [c for c in changes if c.status == "accepted"]
    moves = [
        arrange.Move(line_n=c.line_n, moved_from=c.moved_from, reason=c.reason)
        for c in accepted
        if c.moved_from
    ]
    rewrites = {c.line_n: c.after for c in accepted if c.before is not None and not c.moved_from}
    out = [c.after for c in accepted if c.before is None and c.line_n == 0]
    for n in arrange.apply_moves(list(range(1, len(lines) + 1)), moves):
        out.append(rewrites.get(n, lines[n - 1]))
        out += [c.after for c in accepted if c.before is None and c.line_n == n]
    texts = [t for t in out if t is not None]
    return [DocumentLine(n=n, text=t, proof=[]) for n, t in enumerate(texts, 1)]


def _tx(pool: AsyncConnectionPool, who: Principal) -> AbstractAsyncContextManager[AsyncConnection]:
    return scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id)

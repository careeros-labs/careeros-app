"""Supervised autopilot: settings, Prepare today's list, and the user's own moves on a run.

Nothing here submits, sends or uploads. Prepare picks jobs and checks each one; the person opens
the job, applies, and marks the run submitted (or skips it).
"""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import mark_applied
from careeros_api.autopilot import repo
from careeros_api.autopilot.policy import blocked, eligible, first_step, pick
from careeros_api.autopilot.schemas import (
    AutopilotSettingsIn,
    AutopilotSettingsOut,
    BatchProgressOut,
    BatchWill,
    PlanItemOut,
    PrepareOut,
    PreparePlanOut,
    PrepareSelectedIn,
    ReviewAnswerOut,
    ReviewResumeOut,
    RunCounts,
    RunJobOut,
    RunListOut,
    RunOut,
    RunReviewOut,
    RunState,
    RunUpdateIn,
    SelectedItemOut,
    SelectedPreviewOut,
    StopCode,
)
from careeros_api.bench.shares import still_looking_due
from careeros_api.identity import Principal
from careeros_api.jobs.repo import get_job, jobs_to_apply
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, ConflictError, NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile import default_preferences, legal_reconfirm
from careeros_api.profile.schemas import FormQuestion
from careeros_api.profile.service import match_answers
from careeros_api.tailor.versions import job_pins

CAP_WINDOW = timedelta(hours=24)  # "a day" for the caps: any 24 hours, whatever the time zone
INTERVIEW_PAUSE = timedelta(hours=48)
# shortcut: fit is scored in Python, so Prepare looks at 200 jobs (target-title words first, then
# the newest); store a fit per profile at ingest when a day brings more.
CANDIDATES = 200
CLOSED = ("submitted", "skipped")
IF_IGNORED = "If you do nothing, we will not apply."
# The questions most forms ask, worded so the answer bank's rules know each one (legal ones only
# on their exact wording). key -> question.
REVIEW_QUESTIONS = {
    "authorized_to_work": "Are you legally authorized to work in the United States?",
    "sponsorship": "Will you now or in the future require visa sponsorship?",
    "desired_rate": "What is your desired hourly rate?",
    "salary_expectation": "What are your salary expectations?",
    "start_date": "What is your earliest start date?",
    "notice_period": "What is your notice period?",
    "relocate": "Are you willing to relocate?",
}
NO_PROFILE = "Add the roles you want to your profile first, so CareerOS can judge fit."
LEGAL_RECONFIRM = (
    "Needs you: some legal answers or your work status were not confirmed for 90 days. Nothing"
    " new is prepared until you tap still true on Today."
)
STILL_LOOKING = (
    "Still looking? Nothing new is prepared until you answer on your submit card: you have not"
    " shared it or checked in for 14 days."
)


class RunClosedError(AppError):
    status = 409
    code = "run_closed"
    message = "This run is already marked submitted or skipped."


async def get_settings(pool: AsyncConnectionPool, who: Principal) -> AutopilotSettingsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return _settings_out(await _settings(conn, who), await still_looking_due(conn, who))


async def put_settings(
    pool: AsyncConnectionPool, who: Principal, body: AutopilotSettingsIn
) -> AutopilotSettingsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.save_settings(conn, who.workspace_id, who.user_id, body.model_dump())
        due = await still_looking_due(conn, who)
    return _settings_out(body, due)


async def pause(
    pool: AsyncConnectionPool, who: Principal, until: date | None
) -> AutopilotSettingsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        changed = (await _settings(conn, who)).model_copy(update={"pause_until": until})
        await repo.save_settings(conn, who.workspace_id, who.user_id, changed.model_dump())
        due = await still_looking_due(conn, who)
    return _settings_out(changed, due)


async def prepare(pool: AsyncConnectionPool, kek: Kek, who: Principal, key: UUID) -> PrepareOut:
    """The same key again returns what it made the first time and makes nothing new."""
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.settings(conn, who.workspace_id, who.user_id, lock=True)
        made = await repo.runs_made_with(conn, who.workspace_id, who.user_id, key)
        if made:
            return _prepared(made, None)
        settings = AutopilotSettingsIn(**row) if row else AutopilotSettingsIn()
        stop = await _prepare_stop(conn, kek, who, settings, now)
        if stop is not None:
            return PrepareOut(items=[], stopped=stop[0], message=stop[1], **_flags(stop))
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
        note = await _add_runs(conn, who, settings, prefs, now, key)
        return _prepared(await repo.runs_made_with(conn, who.workspace_id, who.user_id, key), note)


async def list_runs(
    pool: AsyncConnectionPool,
    who: Principal,
    state: RunState | None,
    cursor: str | None,
    limit: int,
) -> RunListOut:
    after = read_cursor(cursor) if cursor else None
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.list_runs(conn, who.workspace_id, who.user_id, state, after, limit + 1)
        found = await repo.counts(conn, who.workspace_id, who.user_id)
    page = rows[:limit]
    last = page[-1] if page and len(rows) > limit else None
    return RunListOut(
        items=[_run(row) for row in page],
        counts=RunCounts(**{s: found.get(s, 0) for s in get_args(RunState)}),
        next_cursor=write_cursor(last["created_at"], last["id"]) if last else None,
    )


async def change(
    pool: AsyncConnectionPool, who: Principal, run_id: UUID, version: int, body: RunUpdateIn
) -> RunOut:
    """Only the person moves a run to submitted or skipped (their click); a closed run stays.
    Submitted also moves the job's application to applied, in the same transaction."""
    if body.state == "submitted":
        reason = "You applied and marked it submitted."
    else:
        reason = f"Skipped by you: {body.reason}" if body.reason else "Skipped by you."
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.run(conn, who.workspace_id, who.user_id, run_id, lock=True)
        if row is None:
            raise NotFoundError
        if row["version"] != version:
            raise ConflictError
        if row["state"] in CLOSED:
            raise RunClosedError
        skipped = (row["state"], row["reason"]) if body.state == "skipped" else None
        await repo.set_state(conn, who.workspace_id, run_id, body.state, reason, skipped)
        if body.state == "submitted":
            await mark_applied(conn, who.workspace_id, who.user_id, row["job_id"])
        changed = await repo.run(conn, who.workspace_id, who.user_id, run_id)
    if changed is None:
        raise RuntimeError("run vanished during its update")
    return _run(changed)


async def review(pool: AsyncConnectionPool, kek: Kek, who: Principal, run_id: UUID) -> RunReviewOut:
    """What applying would use: the resume and the usual form answers, each from the person's
    own saved answer or left for them. Read only; never an AI answer."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.run(conn, who.workspace_id, who.user_id, run_id)
        upload = await repo.newest_resume(conn, who.workspace_id, who.user_id)
    if row is None:
        raise NotFoundError
    questions = [FormQuestion(text=text) for text in REVIEW_QUESTIONS.values()]
    matched = await match_answers(pool, kek, who, questions, row["job_id"])
    answers = [
        ReviewAnswerOut(
            key=key,
            label=label,
            answer=item.value if item.status == "filled" else None,
            source="profile" if item.status == "filled" else "needs_you",
            legal=item.legal,
            needs_reconfirm=item.needs_reconfirm,
        )
        for (key, label), item in zip(REVIEW_QUESTIONS.items(), matched.items, strict=True)
    ]
    return RunReviewOut(
        run=_run(row),
        resume=await _resume(pool, who, row["job_id"], upload),
        answers=answers,
        if_ignored=IF_IGNORED,
    )


async def _resume(
    pool: AsyncConnectionPool, who: Principal, job_id: UUID, upload: dict[str, Any] | None
) -> ReviewResumeOut | None:
    """A tailored version pinned for this company or end client, else the newest upload."""
    pins = await job_pins(pool, who, job_id)
    if pins:
        return ReviewResumeOut(kind="pinned_version", id=pins[0].document_id, name=pins[0].name)
    if upload is None:
        return None
    return ReviewResumeOut(kind="newest_upload", id=upload["id"], name=upload["filename"])


async def undo_skip(
    pool: AsyncConnectionPool, who: Principal, run_id: UUID, version: int
) -> RunOut:
    """Puts a run the person skipped back where it was. A safety skip or a submitted run is
    closed for good; a run that is not skipped has nothing to undo."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.run(conn, who.workspace_id, who.user_id, run_id, lock=True)
        if row is None:
            raise NotFoundError
        if row["version"] != version or row["state"] not in CLOSED:
            raise ConflictError
        if row["skipped_from"] is None:
            raise RunClosedError
        reason = row["reason_before_skip"] or "Back in your list: you undid the skip."
        await repo.set_state(conn, who.workspace_id, run_id, row["skipped_from"], reason)
        changed = await repo.run(conn, who.workspace_id, who.user_id, run_id)
    if changed is None:
        raise RuntimeError("run vanished during its undo")
    return _run(changed)


async def _stop(
    conn: AsyncConnection, who: Principal, settings: AutopilotSettingsIn, now: datetime
) -> tuple[StopCode, str] | None:
    if settings.mode == "off":
        return "off", "Autopilot is off. Turn on Careful mode to prepare a list."
    if settings.pause_until is not None and settings.pause_until >= now.date():
        day = settings.pause_until.isoformat()
        return "paused", f"Autopilot is paused until {day}. Nothing new is prepared."
    soon = await repo.next_interview(
        conn, who.workspace_id, who.user_id, now, now + INTERVIEW_PAUSE
    )
    if soon is not None:
        return "interview_soon", (
            "You have an interview within 48 hours, so nothing new is prepared. "
            "Autopilot carries on after it."
        )
    return None


async def _prepare_stop(
    conn: AsyncConnection, kek: Kek, who: Principal, settings: AutopilotSettingsIn, now: datetime
) -> tuple[StopCode, str] | None:
    """Why Prepare makes nothing new: off, then the stops a chosen batch has too (CO-ANS-09: a
    stale legal core stops cloud runs until the person confirms it)."""
    if settings.mode == "off":
        return await _stop(conn, who, settings, now)
    return await _batch_stop(conn, kek, who, settings, now)


async def _add_runs(
    conn: AsyncConnection,
    who: Principal,
    settings: AutopilotSettingsIn,
    prefs: dict[str, Any],
    now: datetime,
    key: UUID,
) -> str | None:
    """Makes the day's plan: a run for each picked job and a skipped run for each blocked one;
    returns the cap note, if a cap held jobs back."""
    plan = await _daily_plan(conn, who, settings, prefs, now)
    for card, _, reason, state in plan.items:
        if state is not None:
            values = {"workspace_id": who.workspace_id, "user_id": who.user_id}
            await repo.add_run(
                conn, values | {"job_id": card.id, "state": state, "reason": reason, "key": key}
            )
    return plan.note


@dataclass(frozen=True)
class DailyPlan:
    # (job, what happens, why, the run state to make or None), picked first, then skipped, then
    # held back by a cap.
    items: list[tuple[JobCard, BatchWill, str, RunState | None]]
    note: str | None  # the cap note, if a cap held jobs back
    not_matching: int  # recent jobs under the fit minimum, too old, or on a tax term not taken
    left_today: int


async def _daily_plan(
    conn: AsyncConnection,
    who: Principal,
    settings: AutopilotSettingsIn,
    prefs: dict[str, Any],
    now: datetime,
) -> DailyPlan:
    """What Prepare does today, without doing it: the plan preview and Prepare both use it."""
    history = await repo.run_history(conn, who.workspace_id, who.user_id, now - CAP_WINDOW)
    words = [word for title in prefs.get("titles") or [] for word in title.split()]
    rows = await jobs_to_apply(
        conn,
        who.workspace_id,
        now - timedelta(days=settings.max_age_days),
        words,
        [h["job_id"] for h in history],
        CANDIDATES,
    )
    facts = {row["id"]: row["facts"] for row in rows}
    cards = [card for row in rows if eligible(card := job_card(row, None, prefs), settings, now)]
    cards.sort(key=_best_first)
    counted = [h for h in history if h["counts"]]
    held: list[tuple[JobCard, str]] = []
    picked, note = pick(
        [card for card in cards if blocked(card) is None],
        settings,
        used_today=len(counted),
        by_company=Counter(h["company"] or "" for h in counted),
        held=held,
    )
    items: list[tuple[JobCard, BatchWill, str, RunState | None]] = []
    for card in picked:
        state, reason = first_step(card, facts[card.id])
        items.append((card, "prepare" if state == "ready_for_you" else "needs_you", reason, state))
    items += [(card, "skip", why, "skipped") for card in cards if (why := blocked(card))]
    items += [(card, "wait", why, None) for card, why in held]
    left = max(0, settings.daily_cap - len(counted))
    return DailyPlan(items, note, len(rows) - len(cards), left)


TAKES = "A few seconds: Careful mode only makes the list. You open and submit each one yourself."


async def plan(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> PreparePlanOut:
    """CO-UX-14: what Prepare would do now, from the same code, and nothing is made."""
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        settings = await _settings(conn, who)
        stop = await _prepare_stop(conn, kek, who, settings, now)
        if stop is not None:
            return PreparePlanOut(
                items=[],
                stopped=stop[0],
                message=stop[1],
                left_today=0,
                not_matching=0,
                takes=TAKES,
                daily_cap=settings.daily_cap,
                company_cap=settings.company_cap,
                **_flags(stop),
            )
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
        daily = await _daily_plan(conn, who, settings, prefs, now)
    items = [
        PlanItemOut(job=_job_out(card), will=will, reason=why, fit=card.fit)
        for card, will, why, _ in daily.items
    ]
    return PreparePlanOut(
        items=items,
        stopped=None,
        message=_plan_line(Counter(item.will for item in items)),
        left_today=daily.left_today,
        not_matching=daily.not_matching,
        takes=TAKES,
        daily_cap=settings.daily_cap,
        company_cap=settings.company_cap,
    )


def _plan_line(wills: Counter[str]) -> str:
    """The one line of the plan: "I will prepare 4 jobs · skip 1 for your safety · …"."""
    made = wills["prepare"] + wills["needs_you"]
    if not made and not wills["skip"] and not wills["wait"]:
        return "No new jobs fit your rules today, so nothing will be prepared."
    parts = [f"I will prepare {made} {'job' if made == 1 else 'jobs'}"]
    if wills["needs_you"]:
        parts[0] += f" ({wills['needs_you']} need you first)"
    if wills["skip"]:
        parts.append(f"skip {wills['skip']} for your safety")
    if wills["wait"]:
        parts.append(f"{wills['wait']} {'waits' if wills['wait'] == 1 else 'wait'} for another day")
    parts.append("nothing is sent: you submit each one yourself.")
    return " · ".join(parts)


def _job_out(card: JobCard) -> RunJobOut:
    name = card.company.name if card.company else card.company_as_given.value
    return RunJobOut(id=card.id, title=card.title, company_name=name, apply_url=card.apply_url)


async def progress(pool: AsyncConnectionPool, who: Principal, key: UUID) -> BatchProgressOut:
    """CO-UX-14: the true state of a prepared batch (its Idempotency-Key). Preparing is one step,
    so there is no clock to run: what moves is what the person sends or skips."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.runs_made_with(conn, who.workspace_id, who.user_id, key)
    if not rows:
        raise NotFoundError
    states = Counter(row["state"] for row in rows)
    waiting = len(rows) - states["submitted"] - states["skipped"] - states["failed"]
    parts = [f"{states['submitted']} sent", f"{waiting} waiting for you"]
    parts += [f"{states[s]} {s}" for s in ("skipped", "failed") if states[s]]
    return BatchProgressOut(
        prepared_at=min(row["created_at"] for row in rows),
        total=len(rows),
        waiting=waiting,
        submitted=states["submitted"],
        skipped=states["skipped"],
        failed=states["failed"],
        text=" · ".join(parts) + ". Nothing runs in the background.",
    )


def _best_first(card: JobCard) -> tuple[int, float]:
    return -(card.fit.score if card.fit else 0), -card.first_seen_at.timestamp()


def _prepared(rows: list[dict[str, Any]], note: str | None) -> PrepareOut:
    items = [_run(row) for row in rows]
    ready = sum(item.state != "skipped" for item in items)
    blocked_count = len(items) - ready
    parts = [f"Prepared {ready} {'job' if ready == 1 else 'jobs'} for you." if ready else ""]
    if not items:
        parts = ["No new jobs fit your rules today."]
    if blocked_count:
        parts.append(f"Skipped {blocked_count} for your safety.")
    if note:
        parts.append(note)
    return PrepareOut(items=items, stopped=None, message=" ".join(p for p in parts if p))


async def _settings(conn: AsyncConnection, who: Principal) -> AutopilotSettingsIn:
    row = await repo.settings(conn, who.workspace_id, who.user_id)
    return AutopilotSettingsIn(**row) if row else AutopilotSettingsIn()


def _settings_out(settings: AutopilotSettingsIn, still_looking: bool) -> AutopilotSettingsOut:
    until = settings.pause_until
    paused = until is not None and until >= datetime.now(UTC).date()
    return AutopilotSettingsOut(
        **settings.model_dump(), paused=paused, still_looking_due=still_looking
    )


def _run(row: dict[str, Any]) -> RunOut:
    return RunOut(
        id=row["id"],
        state=row["state"],
        reason=row["reason"],
        job=RunJobOut(
            id=row["job_id"],
            title=row["job_title"],
            company_name=row["company_name"],
            apply_url=row["job_apply_url"],
        ),
        undoable=row["state"] == "skipped" and row["skipped_from"] is not None,
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class CountMismatchError(AppError):
    status = 422
    code = "count_mismatch"
    message = (
        "The number you typed is not the number of jobs that will be prepared. Check the list."
    )


Plan = list[tuple[RunJobOut, BatchWill, str, RunState | None]]


async def _plan(
    conn: AsyncConnection,
    who: Principal,
    settings: AutopilotSettingsIn,
    prefs: dict[str, Any],
    job_ids: list[UUID],
    now: datetime,
) -> Plan:
    """CO-APP-06: what a batch does to each chosen job, in the order chosen. The person picked
    them, so fit and per-company rules do not apply; safety, "already done" and the daily cap do.
    The last item is the run state to make, or None for no run."""
    history = await repo.run_history(conn, who.workspace_id, who.user_id, now - CAP_WINDOW)
    had = {h["job_id"]: h for h in history}
    left = settings.daily_cap - sum(h["counts"] for h in history)
    ids = list(dict.fromkeys(job_ids))
    applied = await repo.applied_jobs(conn, who.workspace_id, who.user_id, ids)
    plan: Plan = []
    for job_id in ids:
        row = await get_job(conn, job_id)  # also a job this person may not see: None
        if row is None:
            job = RunJobOut(
                id=job_id, title="A job you cannot open", company_name=None, apply_url=None
            )
            plan.append((job, "skip", "This job is not available to you.", None))
            continue
        card = job_card(row, None, prefs)
        name = card.company.name if card.company else card.company_as_given.value
        job = RunJobOut(id=card.id, title=card.title, company_name=name, apply_url=card.apply_url)
        if job_id in had:
            # One run per job: picked again, it says what happened to the old one.
            plan.append((job, "skip", _before(had[job_id]), None))
        elif job_id in applied:
            plan.append((job, "skip", "You already applied to this job.", None))
        elif card.open_to_you is not None and card.open_to_you.state == "not_open":
            # Never prepared, even when picked; the person can still open it and apply by hand.
            said = card.open_to_you
            words = f"“{said.quote}”" if said.quote else said.reason
            plan.append((job, "skip", f"Not open to you: {words}", None))
        elif (why := blocked(card)) is not None:
            plan.append((job, "skip", why, "skipped"))
        elif left <= 0:
            note = f"Daily cap: at most {settings.daily_cap} a day. This one waits for another day."
            plan.append((job, "wait", note, None))
        else:
            state, reason = first_step(card, row["facts"])
            plan.append(
                (job, "prepare" if state == "ready_for_you" else "needs_you", reason, state)
            )
            left -= 1
    return plan


def _before(run: dict[str, Any]) -> str:
    if run["state"] == "submitted":
        return "Already prepared and sent."
    if run["state"] == "failed":
        return "Prepared before, but it failed. Open the job to apply yourself."
    if run["state"] == "skipped" and run["undoable"]:
        return "You skipped this before: undo the skip in the review list to bring it back."
    if run["state"] == "skipped":
        return "Skipped before for your safety; it is never prepared."
    return "Already in your review list."


def _flags(stop: tuple[StopCode, str]) -> dict[str, bool]:
    """The same flags plain Prepare sets, so the screen can offer the same answer."""
    return {
        "still_looking_due": stop[1] == STILL_LOOKING,
        "legal_reconfirm_due": stop[1] == LEGAL_RECONFIRM,
    }


def _counted(plan: Plan) -> int:
    return sum(will in ("prepare", "needs_you") for _, will, _, _ in plan)


async def _batch_stop(
    conn: AsyncConnection, kek: Kek, who: Principal, settings: AutopilotSettingsIn, now: datetime
) -> tuple[StopCode, str] | None:
    """The person's own safety stops. "Off" does not stop a batch: choosing the jobs is the
    person's own click, never Autopilot picking."""
    # _stop says "off" first; checked as if on, so pause and an interview soon still stop it.
    stop = await _stop(conn, who, settings.model_copy(update={"mode": "careful"}), now)
    if stop is not None:
        return stop
    if await still_looking_due(conn, who):
        return "paused", STILL_LOOKING
    if await default_preferences(conn, kek, who.workspace_id) is None:
        return "no_profile", NO_PROFILE
    if await legal_reconfirm(conn, who.workspace_id) is not None:
        return "paused", LEGAL_RECONFIRM
    return None


async def preview_selected(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, job_ids: list[UUID]
) -> SelectedPreviewOut:
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        settings = await _settings(conn, who)
        stop = await _batch_stop(conn, kek, who, settings, now)
        if stop is not None:
            return SelectedPreviewOut(
                items=[], to_type=0, stopped=stop[0], message=stop[1], **_flags(stop)
            )
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
        plan = await _plan(conn, who, settings, prefs, job_ids, now)
    n = _counted(plan)
    return SelectedPreviewOut(
        items=[SelectedItemOut(job=job, will=will, reason=why) for job, will, why, _ in plan],
        to_type=n,
        stopped=None,
        message=f"Type {n} to prepare {n}. Nothing is sent: each one waits in your review list.",
    )


async def prepare_selected(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, key: UUID, body: PrepareSelectedIn
) -> PrepareOut:
    """The same plan as the preview, made only when the typed count matches. The same
    Idempotency-Key again returns the first answer's runs. Nothing is ever submitted."""
    now = datetime.now(UTC)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        row = await repo.settings(conn, who.workspace_id, who.user_id, lock=True)
        made = await repo.runs_made_with(conn, who.workspace_id, who.user_id, key)
        if made:
            return _prepared(made, None)
        settings = AutopilotSettingsIn(**row) if row else AutopilotSettingsIn()
        stop = await _batch_stop(conn, kek, who, settings, now)
        if stop is not None:
            return PrepareOut(items=[], stopped=stop[0], message=stop[1], **_flags(stop))
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
        plan = await _plan(conn, who, settings, prefs, body.job_ids, now)
        if body.typed_count != _counted(plan):
            raise CountMismatchError(expected=_counted(plan))
        for job, _, reason, state in plan:
            if state is not None:
                values = {"workspace_id": who.workspace_id, "user_id": who.user_id}
                await repo.add_run(
                    conn, values | {"job_id": job.id, "state": state, "reason": reason, "key": key}
                )
        return _prepared(await repo.runs_made_with(conn, who.workspace_id, who.user_id, key), None)


async def undo_batch(pool: AsyncConnectionPool, who: Principal, key: UUID) -> PrepareOut:
    """Takes back every run of this batch that still waits for the person; a submitted run
    stays submitted. Each becomes "skipped by you", so its own Undo can still bring it back."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        rows = await repo.runs_made_with(conn, who.workspace_id, who.user_id, key)
        if not rows:
            raise NotFoundError
        open_runs = [r for r in rows if r["state"] not in CLOSED]
        for r in open_runs:
            reason = "Skipped by you: the batch was taken back."
            await repo.set_state(
                conn, who.workspace_id, r["id"], "skipped", reason, (r["state"], r["reason"])
            )
        after = await repo.runs_made_with(conn, who.workspace_id, who.user_id, key)
    n = len(open_runs)
    sent = sum(r["state"] == "submitted" for r in rows)
    # Never "nothing was sent" when one was.
    tail = (
        f"{sent} was already sent and stays sent."
        if sent == 1
        else (f"{sent} were already sent and stay sent." if sent else "Nothing was sent.")
    )
    return PrepareOut(
        items=[_run(r) for r in after],
        stopped=None,
        message=f"Took back {n} {'job' if n == 1 else 'jobs'}. {tail}",
    )

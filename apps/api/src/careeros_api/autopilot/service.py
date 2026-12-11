"""Supervised autopilot: settings, Prepare today's list, and the user's own moves on a run.

Nothing here submits, sends or uploads. Prepare picks jobs and checks each one; the person opens
the job, applies, and marks the run submitted (or skips it).
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args
from uuid import UUID

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.activity import decisions
from careeros_api.applications import mark_applied
from careeros_api.autopilot import levels, repo, switches
from careeros_api.autopilot.policy import blocked, eligible, first_step, pick
from careeros_api.autopilot.schemas import (
    ApplyMetricsOut,
    ApplyMetricsRow,
    AutonomyLevelOut,
    AutonomyLevelsOut,
    AutopilotEvidenceOut,
    AutopilotSettingsIn,
    AutopilotSettingsOut,
    AutopilotTaskEvidenceOut,
    PrepareOut,
    ReasonCode,
    ReviewAnswerOut,
    ReviewResumeOut,
    RunCounts,
    RunJobOut,
    RunListOut,
    RunOut,
    RunReviewOut,
    RunState,
    RunUpdateIn,
    StopCode,
)
from careeros_api.bench.shares import still_looking_due
from careeros_api.identity import Principal
from careeros_api.jobs.repo import jobs_to_apply
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.matching.fit import weights as fit_weights
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    ConflictError,
    LevelAboveCeilingError,
    LevelNeedsEvidenceError,
    NotFoundError,
    UsageLimitReachedError,
)
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile import default_preferences, legal_reconfirm
from careeros_api.profile.schemas import FormQuestion
from careeros_api.profile.service import match_answers
from careeros_api.tailor.versions import job_pins
from careeros_api.usage.window import day_window, limit_for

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


def _level_out(
    task: str, level: int, dropped_at: datetime | None = None, dropped_reason: str | None = None
) -> AutonomyLevelOut:
    return AutonomyLevelOut(
        dropped_at=dropped_at,
        dropped_reason=dropped_reason,
        task=task,
        label=levels.LABEL[task],
        level=level,
        default=levels.DEFAULT[task],
        ceiling=levels.CEILING[task],
        allowed=levels.ALLOWED[task],
    )


async def get_levels(pool: AsyncConnectionPool, who: Principal) -> AutonomyLevelsOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _demote(conn, who, datetime.now(UTC))
        mine = await repo.levels(conn, who.user_id)
    # A stored level above today's ceiling (a ceiling only ever goes down) is shown at the ceiling.
    rows = {t: mine.get(t, (levels.DEFAULT[t], None, None, None)) for t in levels.TASKS}
    return AutonomyLevelsOut(
        tasks=[
            _level_out(t, min(lv, levels.CEILING[t]), at, why)
            for t, (lv, at, why, _) in rows.items()
        ]
    )


async def set_level(
    pool: AsyncConnectionPool, who: Principal, task: str, level: int
) -> AutonomyLevelOut:
    if task not in levels.CEILING:
        raise NotFoundError()
    if level > levels.CEILING[task]:
        raise LevelAboveCeilingError(ceiling=levels.CEILING[task])
    if level > levels.ALLOWED[task]:
        raise LevelNeedsEvidenceError(allowed=levels.ALLOWED[task])
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.save_level(conn, who.workspace_id, who.user_id, task, level)
    return _level_out(task, level)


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
        stop = await _stop(conn, who, settings, now)
        if stop is not None:
            return PrepareOut(items=[], stopped=stop[0], message=stop[1])
        # A global switch or the person's own stops everything before any run is made.
        if (held := await switches.blocked(conn, who.user_id, "")) is not None:
            return PrepareOut(items=[], stopped="paused", message=held)
        if await still_looking_due(conn, who):
            return PrepareOut(
                items=[], stopped="paused", message=STILL_LOOKING, still_looking_due=True
            )
        prefs = await default_preferences(conn, kek, who.workspace_id)
        if prefs is None:
            return PrepareOut(items=[], stopped="no_profile", message=NO_PROFILE)
        # CO-ANS-09: a stale legal core stops cloud runs until the person confirms it.
        if await legal_reconfirm(conn, who.workspace_id) is not None:
            return PrepareOut(
                items=[], stopped="paused", message=LEGAL_RECONFIRM, legal_reconfirm_due=True
            )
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
        # The evidence counters never count a run whose skip was undone as clean.
        await activity.record(
            conn, "autopilot.undo_skip", job_id=row["job_id"], data={"run_id": str(run_id)}
        )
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


async def _add_runs(
    conn: AsyncConnection,
    who: Principal,
    settings: AutopilotSettingsIn,
    prefs: dict[str, Any],
    now: datetime,
    key: UUID,
) -> str | None:
    """Adds a run for each picked job and a skipped run for each blocked one; returns the cap
    note, if a cap held jobs back."""
    # CO-ADM-02: the free service's own daily limit, on top of the person's daily_cap setting.
    start, end = await day_window(conn, who.user_id, now)
    cap = limit_for("auto_applies")
    if await repo.counted_since(conn, who.workspace_id, who.user_id, start) >= cap:
        wait = {"Retry-After": str(int((end - now).total_seconds()) + 1)}
        raise UsageLimitReachedError(
            headers=wait, key="auto_applies", limit=cap, resets_at=end.isoformat()
        )
    settings = settings.model_copy(update={"daily_cap": min(settings.daily_cap, cap)})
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
    # A paused ATS gets no new run; the note says why.
    sources = await repo.job_sources(conn, [card.id for card in cards])
    paused = {}
    for ats in sorted(set(sources.values())):
        if (held := await switches.blocked(conn, who.user_id, ats)) is not None:
            paused[ats] = held
    cards = [card for card in cards if sources[card.id] not in paused]
    counted = [h for h in history if h["counts"]]
    picked, note = pick(
        [card for card in cards if blocked(card) is None],
        settings,
        used_today=len(counted),
        by_company=Counter(h["company"] or "" for h in counted),
    )
    new = [(card, *first_step(card, facts[card.id])) for card in picked]
    new += [(card, "skipped", *why) for card in cards if (why := blocked(card)) is not None]
    for card, state, code, reason in new:
        added = await repo.add_run(
            conn,
            {
                "workspace_id": who.workspace_id,
                "user_id": who.user_id,
                "job_id": card.id,
                "state": state,
                "reason": reason,
                "code": code,
                "key": key,
            },
        )
        if added is not None:
            await _log_why(conn, added, card, state, reason)
    return " ".join([*paused.values(), *([note] if note else [])]) or None


async def _log_why(
    conn: AsyncConnection, run_id: UUID, card: JobCard, state: str, reason: str
) -> None:
    """CO-FND-05: keeps why this job was prepared or skipped, in words built from the rules."""
    fit = card.fit
    head = (
        f"Skipped for your safety: {reason}"
        if state == "skipped"
        else f"Prepared because it fits your rules: {reason}"
    )
    score = f" Fit {fit.score} of 100 ({fit.label})." if fit else " No fit score yet."
    inputs = {
        "job_id": str(card.id),
        "state": state,
        "fit": fit.model_dump(mode="json") if fit else None,
    }
    await decisions.log(
        conn, "recommendation", run_id, fit_weights()["version"], head + score, inputs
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


# A promotion of an irreversible task (submitting an application) needs 30 clean runs (CO-AUTO-03).
CLEAN_NEEDED = 30
DROP_AFTER = 2  # undos or edits in DROP_WINDOW would drop a level (CO-AUTO-04)
DROP_WINDOW = timedelta(days=7)
UNUSED = timedelta(days=30)
APPROVAL_OF = 20  # CO-AUTO-08: the last 20 finished runs ...
APPROVAL_MIN = 14  # ... and at least 14 of them (70%) sent without changes
EVIDENCE_NOTE = "Nothing moves above L1 until the owner decides."


async def evidence(pool: AsyncConnectionPool, who: Principal) -> AutopilotEvidenceOut:
    """Read-only counters for the apply task; nothing here changes a level (D34)."""
    keys = [f"answer.{key}" for key in REVIEW_QUESTIONS]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        now = datetime.now(UTC)
        await _demote(conn, who, now)
        runs = await repo.evidence_runs(conn, who.workspace_id, who.user_id, keys)
        mine = await repo.levels(conn, who.user_id)
    _, since, _, touched = mine.get(APPLY_LEVEL_TASK, (0, None, None, None))
    return AutopilotEvidenceOut(
        tasks=[_apply_evidence(runs, now, since, touched)], note=EVIDENCE_NOTE
    )


# The evidence "apply" task is the levels task below. Only apply has counters today: the other
# tasks get the same drop when they get counters (shortcut: one task, add a map then).
APPLY_LEVEL_TASK = "apply_greenhouse_lever_ashby"


async def _demote(conn: AsyncConnection, who: Principal, now: datetime) -> None:
    """CO-AUTO-04, applied whenever levels or evidence are read (the simplest correct place: no
    worker lag, and the reader sees the result). Events before the last drop are spent, so the
    same events never drop a task twice; the write only lands if the row is as it was read."""
    mine = await repo.levels(conn, who.user_id)
    level, since, _, touched = mine.get(
        APPLY_LEVEL_TASK, (levels.DEFAULT[APPLY_LEVEL_TASK], None, None, None)
    )
    if level < 1:
        return
    keys = [f"answer.{key}" for key in REVIEW_QUESTIONS]
    runs = await repo.evidence_runs(conn, who.workspace_id, who.user_id, keys)
    cause = _apply_evidence(runs, now, since, touched).would_drop
    if cause:
        reason = cause.replace("Would drop one level", f"Dropped to L{level - 1}", 1)
        await repo.drop_level(
            conn, who.workspace_id, who.user_id, APPLY_LEVEL_TASK, level, since, now, reason
        )


def _finished_since(runs: list[dict[str, Any]], since: datetime | None) -> list[dict[str, Any]]:
    """Submitted or undone runs after the last drop, newest APPROVAL_OF of them."""
    done = [
        (run["undone_at"] or run["updated_at"], run)
        for run in runs
        if run["state"] == "submitted" or run["undone_at"] is not None
    ]
    done = [d for d in done if since is None or d[0] > since]
    return [run for _, run in sorted(done, key=lambda d: d[0])[-APPROVAL_OF:]]


def _apply_evidence(
    runs: list[dict[str, Any]],
    now: datetime,
    since: datetime | None = None,
    touched: datetime | None = None,
) -> AutopilotTaskEvidenceOut:
    """`since`: the last automatic drop (events up to it are spent). `touched`: the level row's last
    change, a drop or a level set by hand, which counts as use."""
    submitted = [run for run in runs if run["state"] == "submitted"]
    undone = [run for run in runs if run["undone_at"] is not None]
    edited = [run for run in submitted if run["edited"]]
    clean = [run for run in submitted if not run["edited"] and run["undone_at"] is None]
    # In time order: a clean submit adds one; an edited or undone one, or an undo, starts again.
    events = [(run["updated_at"], run in clean) for run in submitted]
    events += [(run["undone_at"], False) for run in undone]
    streak = 0
    for _, was_clean in sorted(events, key=lambda event: event[0]):
        streak = streak + 1 if was_clean else 0
    # Events at or before the last automatic drop are spent (`since`).
    floor = max(now - DROP_WINDOW, since) if since else now - DROP_WINDOW
    # One run counts once, even when it was undone and then sent with an edit.
    recent = sum(
        (run["edited"] and run["edited_at"] > floor)
        or (run["undone_at"] is not None and run["undone_at"] > floor)
        for run in runs
    )
    last = _finished_since(runs, since)
    ok = sum(r["state"] == "submitted" and not r["edited"] and r["undone_at"] is None for r in last)
    would_drop = None
    if recent >= DROP_AFTER:
        would_drop = f"Would drop one level: {recent} runs needed you to undo or edit this week."
    elif len(last) == APPROVAL_OF and ok < APPROVAL_MIN:
        would_drop = (
            f"Would drop one level: only {ok} of your last {APPROVAL_OF} were sent without changes."
        )
    elif (
        runs
        and max([run["created_at"] for run in runs] + [touched or since or now - 2 * UNUSED])
        < now - UNUSED
    ):
        would_drop = "Would drop one level: not used for 30 days."
    return AutopilotTaskEvidenceOut(
        task="apply",
        submitted=len(submitted),
        clean=len(clean),
        edited=len(edited),
        undone=len(undone),
        clean_in_a_row=streak,
        needed=CLEAN_NEEDED,
        text=f"{streak} of {CLEAN_NEEDED} clean in a row · {len(edited)} edited · "
        f"{len(undone)} undone",
        would_drop=would_drop,
    )


AUTO_SUBMITS = "No automatic submits yet."
NOT_COUNTED = ["duplicate postings left out by Prepare"]
SAFETY: tuple[ReasonCode, ...] = ("possible_scam", "hidden_company")
NEEDS_YOU: tuple[ReasonCode, ...] = ("no_apply_link", "legal_question")
RATE_FROM = 10  # a rate on fewer submitted runs says more about luck than the job source


async def apply_metrics(pool: AsyncConnectionPool, who: Principal, days: int) -> ApplyMetricsOut:
    """CO-AUTO-18 for supervised runs, per day and job source. Counts carry their denominator."""
    since = datetime.now(UTC) - timedelta(days=days)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        runs = await repo.metric_runs(conn, who.workspace_id, who.user_id, since)
    groups: dict[tuple[date, str], list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault((run["day"], run["source"]), []).append(run)
    rows = [_metrics_row(day, source, group) for (day, source), group in groups.items()]
    rows.sort(key=lambda row: (-row.day.toordinal(), row.source))
    return ApplyMetricsOut(days=days, rows=rows, auto_submits=AUTO_SUBMITS, not_counted=NOT_COUNTED)


def _metrics_row(day: date, source: str, runs: list[dict[str, Any]]) -> ApplyMetricsRow:
    codes = Counter(run["reason_code"] for run in runs)
    submitted = sum(run["state"] == "submitted" for run in runs)
    confirmed = sum(bool(run["confirmed"]) for run in runs)
    return ApplyMetricsRow(
        day=day,
        source=source,
        prepared=len(runs),
        submitted=submitted,
        confirmed=confirmed,
        confirmed_text=f"{confirmed} of {submitted} confirmed",
        confirmation_rate=round(confirmed / submitted, 2) if submitted >= RATE_FROM else None,
        needs_you={code: codes[code] for code in NEEDS_YOU if codes[code]},
        skipped_for_safety={code: codes[code] for code in SAFETY if codes[code]},
        unknown_reason=codes["unknown"],
    )

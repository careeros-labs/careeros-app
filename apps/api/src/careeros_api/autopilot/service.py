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

from careeros_api.applications import mark_applied
from careeros_api.autopilot import repo
from careeros_api.autopilot.policy import blocked, eligible, first_step, pick
from careeros_api.autopilot.schemas import (
    ApplyMetricsOut,
    ApplyMetricsRow,
    AutopilotSettingsIn,
    AutopilotSettingsOut,
    PrepareOut,
    ReasonCode,
    RunCounts,
    RunJobOut,
    RunListOut,
    RunOut,
    RunState,
    RunUpdateIn,
    StopCode,
)
from careeros_api.bench.shares import still_looking_due
from careeros_api.identity import Principal
from careeros_api.jobs.repo import jobs_to_apply
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, ConflictError, NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile import default_preferences, legal_reconfirm

CAP_WINDOW = timedelta(hours=24)  # "a day" for the caps: any 24 hours, whatever the time zone
INTERVIEW_PAUSE = timedelta(hours=48)
# shortcut: fit is scored in Python, so Prepare looks at 200 jobs (target-title words first, then
# the newest); store a fit per profile at ingest when a day brings more.
CANDIDATES = 200
CLOSED = ("submitted", "skipped")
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
        stop = await _stop(conn, who, settings, now)
        if stop is not None:
            return PrepareOut(items=[], stopped=stop[0], message=stop[1])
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
        await repo.set_state(conn, who.workspace_id, run_id, body.state, reason)
        if body.state == "submitted":
            await mark_applied(conn, who.workspace_id, who.user_id, row["job_id"])
        changed = await repo.run(conn, who.workspace_id, who.user_id, run_id)
    if changed is None:
        raise RuntimeError("run vanished during its update")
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
    picked, note = pick(
        [card for card in cards if blocked(card) is None],
        settings,
        used_today=len(counted),
        by_company=Counter(h["company"] or "" for h in counted),
    )
    new = [(card, *first_step(card, facts[card.id])) for card in picked]
    new += [(card, "skipped", *why) for card in cards if (why := blocked(card)) is not None]
    for card, state, code, reason in new:
        await repo.add_run(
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
    return note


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
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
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

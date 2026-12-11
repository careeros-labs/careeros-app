"""CO-NTF-03: one feed of what happened to the person or needs them, built from the records the
other modules keep (no notifications table): stage moves and replies CareerOS or an agent made,
interviews within 48 hours, follow-ups due (the follow-ups module's one rule), automatic runs that
need you, were submitted or failed, and support answers. Seen = opened the bell after it came."""

from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import jobs_of
from careeros_api.followups import follow_ups_due
from careeros_api.identity import Principal
from careeros_api.interviews.service import interviews
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.service import job_card
from careeros_api.notifications import repo
from careeros_api.notifications.schemas import NotificationOut, NotificationsOut, QuietHours
from careeros_api.platform import clock
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences
from careeros_api.today.service import CANDIDATES, CONTRACT_TYPES, NEW_FOR, strong_matches

WINDOW = timedelta(days=14)
SOON = timedelta(hours=48)
LIMIT = 30
STAGES = {
    "saved": "Saved",
    "applied": "Applied",
    "submitted_by_vendor": "Submitted by vendor",
    "screening": "Screening",
    "assessment": "Assessment",
    "interview": "Interview",
    "offer": "Offer",
    "negotiating": "Negotiating",
    "accepted": "Accepted",
    "rejected": "Not selected",
    "withdrawn": "Withdrawn",
    "ghosted": "No reply",
}
RUNS = {"needs_you": "run_needs_you", "submitted": "run_submitted", "failed": "run_failed"}


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def is_quiet(window: dict[str, Any] | None, now: datetime) -> bool:
    """The local time of day is inside the window ("HH:MM", start included, end excluded)."""
    if not window:
        return False
    here = now.strftime("%H:%M")
    start, end = window["start"], window["end"]
    return bool(start <= here < end if start < end else here >= start or here < end)


def _open(application_id: object) -> str:
    return f"/applications?open={application_id}"


async def _new_and_waiting(
    conn: AsyncConnection, kek: Kek, who: Principal, now: datetime, add: Callable[..., None]
) -> None:
    """New strong matches (the Today rule) and mail waiting for an answer, one item each."""
    prefs = await default_preferences(conn, kek, who.workspace_id)
    if prefs is not None:
        words = [word for title in prefs.get("titles") or [] for word in title.split()]
        rows = await fresh_jobs(conn, who.workspace_id, now - NEW_FOR, words, CANDIDATES)
        cards = strong_matches(
            [job_card(row, None, prefs) for row in rows],
            contract_first=bool(CONTRACT_TYPES & set(prefs.get("employment_types") or ())),
        )
        if cards:
            newest = max(card.first_seen_at for card in cards)
            add(
                newest,
                id=f"new_matches:{len(cards)}:{newest:%Y%m%d%H%M}",
                kind="new_matches",
                title="New jobs",
                text=f"{_plural(len(cards), 'new job fits', 'new jobs fit')} you",
                at=newest,
                href="/jobs",
            )
    waiting, latest = await repo.open_mail_suggestions(conn, who.workspace_id, who.user_id)
    if waiting and latest is not None:
        add(
            latest,
            id=f"mail_needs_you:{waiting}",
            kind="mail_needs_you",
            title="Email",
            text=f"{_plural(waiting, 'email needs', 'emails need')} a look",
            at=latest,
            href="/inbox",
        )


async def feed(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> NotificationsOut:
    now = datetime.now(UTC)
    since = now - WINDOW
    # (when it became news, the item); "at" is when it happens, which for an interview is ahead.
    news: list[tuple[datetime, NotificationOut]] = []

    def add(became: datetime, **item: object) -> None:
        news.append((became, NotificationOut(unread=False, **item)))  # type: ignore[arg-type]

    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        seen = await repo.seen_at(conn, who.user_id)
        zone = await clock.person_zone(conn, who.user_id)
        quiet = is_quiet(await repo.quiet_hours(conn, who.user_id), now.astimezone(zone))
        moves = await repo.moves_by_others(conn, who.workspace_id, since, LIMIT)
        due = [
            item
            for item in await follow_ups_due(conn, who.workspace_id, who.user_id, now.date())
            if item.reason == "follow_up"
        ]
        titles = await jobs_of(conn, who.workspace_id, list({m["application_id"] for m in moves}))
        for move in moves:
            job = titles.get(move["application_id"])
            if job is None:
                continue
            replied = move["type"] == "reply_received"
            add(
                move["at"],
                id=f"{move['type']}:{move['id']}",
                kind=move["type"],
                title=job.title,
                text="They replied" if replied else f"Moved to {STAGES[move['to_stage']]}",
                at=move["at"],
                href=_open(move["application_id"]),
            )
        for item in due:
            became = datetime.combine(item.due_on, time(), UTC)
            add(
                became,
                id=f"follow_up_due:{item.application_id}:{item.due_on}",
                kind="follow_up_due",
                title=item.job.title,
                text="Time to follow up",
                at=became,
                href=_open(item.application_id),
            )
        await _new_and_waiting(conn, kek, who, now, add)
        for run in await repo.runs(conn, who.workspace_id, who.user_id, since, LIMIT):
            add(
                run["updated_at"],
                id=f"run:{run['id']}:{run['state']}",
                kind=RUNS[run["state"]],
                title=run["title"],
                text=run["reason"],
                at=run["updated_at"],
                href="/autopilot",
            )
        for reply in await repo.support_replies(conn, who.user_id, since, LIMIT):
            add(
                reply["created_at"],
                id=f"support_reply:{reply['id']}",
                kind="support_reply",
                title="Support",
                text="Support answered your question",
                at=reply["created_at"],
                href="/settings",
            )
    for round_ in (await interviews(pool, kek, who, upcoming=True, limit=LIMIT)).items:
        if round_.starts_at - SOON <= now:
            add(
                max(round_.starts_at - SOON, since),
                id=f"interview_soon:{round_.id}",
                kind="interview_soon",
                title=round_.job.title,
                text="Interview soon",
                at=round_.starts_at,
                href=_open(round_.application_id),
            )
    news = [entry for entry in news if entry[0] <= now]
    news.sort(key=lambda entry: entry[0], reverse=True)
    items = [
        item.model_copy(update={"unread": not quiet and (seen is None or became > seen)})
        for became, item in news[:LIMIT]
    ]
    return NotificationsOut(unread=sum(item.unread for item in items), quiet=quiet, items=items)


async def mark_seen(pool: AsyncConnectionPool, who: Principal) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        zone = await clock.person_zone(conn, who.user_id)
        # Nothing was shown as new in quiet hours, so opening the bell must not use it up.
        if not is_quiet(await repo.quiet_hours(conn, who.user_id), datetime.now(zone)):
            await repo.mark_seen(conn, who.user_id)


async def quiet_hours(pool: AsyncConnectionPool, who: Principal) -> QuietHours | None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        window = await repo.quiet_hours(conn, who.user_id)
    return QuietHours(**window) if window else None


async def set_quiet_hours(
    pool: AsyncConnectionPool, who: Principal, window: QuietHours | None
) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.set_quiet_hours(conn, who.user_id, window.model_dump() if window else None)

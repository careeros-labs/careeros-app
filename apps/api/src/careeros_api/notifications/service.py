"""CO-NTF-03: one feed of what happened to the person or needs them, built from the records the
other modules keep (no notifications table): stage moves and replies CareerOS or an agent made,
interviews within 48 hours, follow-ups due (the follow-ups module's one rule), automatic runs that
need you, were submitted or failed, and support answers. Seen = opened the bell after it came."""

from datetime import UTC, datetime, time, timedelta

from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import jobs_of
from careeros_api.followups import follow_ups_due
from careeros_api.identity import Principal
from careeros_api.interviews.service import interviews
from careeros_api.notifications import repo
from careeros_api.notifications.schemas import NotificationOut, NotificationsOut
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx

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


def _open(application_id: object) -> str:
    return f"/applications?open={application_id}"


async def feed(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> NotificationsOut:
    now = datetime.now(UTC)
    since = now - WINDOW
    # (when it became news, the item); "at" is when it happens, which for an interview is ahead.
    news: list[tuple[datetime, NotificationOut]] = []

    def add(became: datetime, **item: object) -> None:
        news.append((became, NotificationOut(unread=False, **item)))  # type: ignore[arg-type]

    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        seen = await repo.seen_at(conn, who.user_id)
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
        item.model_copy(update={"unread": seen is None or became > seen})
        for became, item in news[:LIMIT]
    ]
    return NotificationsOut(unread=sum(item.unread for item in items), items=items)


async def mark_seen(pool: AsyncConnectionPool, who: Principal) -> None:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.mark_seen(conn, who.user_id)

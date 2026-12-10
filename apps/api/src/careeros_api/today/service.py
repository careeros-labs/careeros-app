"""Today: what the person should do now, in one answer.

Follow-ups: an application that was applied, submitted by a vendor or in screening and has not
changed for FOLLOW_UP_DAYS (the old app's default reminder, 7 days after applying). New matches:
open jobs first seen in the last day with an excellent or good fit that the person has not saved
yet. Saved jobs waiting: saved SAVED_DAYS or more ago and still only saved. Closed jobs never
show: there is nothing left to do for them.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.interviews.review import asks_for_questions, reviews_due
from careeros_api.interviews.service import interviews
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences, legal_reconfirm
from careeros_api.today import repo
from careeros_api.today.schemas import TodayApplication, TodayCounts, TodayOut

FOLLOW_UP_DAYS = 7
SAVED_DAYS = 3
FOLLOW_UP_STAGES = ("applied", "submitted_by_vendor", "screening")
MAX_ITEMS = 7  # the decision inbox shows at most 7 cards
MAX_MATCHES = 5  # Today shows at most 5 job cards
STRONG = ("excellent", "good")
NEW_FOR = timedelta(hours=24)
SOON = timedelta(days=7)  # interviews in the coming week
PAST_ROUNDS = 100
# shortcut: fit is scored in Python, so only 200 jobs of the day are scored (titles with a word of
# a target title first, then the newest); store a fit per profile at ingest when a day brings more.
CANDIDATES = 200

NEXT_STEP = {
    "applied": "Send {company} a short note: you applied {days} days ago and are still interested.",
    "submitted_by_vendor": "Ask the recruiter who submitted you whether {company} has replied.",
    "screening": "Ask {company} what the next step is after your screening.",
    "saved": "Apply to {company}, or remove it if it no longer fits.",
}


async def today(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> TodayOut:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        due = await repo.waiting(
            conn, who.workspace_id, FOLLOW_UP_STAGES, FOLLOW_UP_DAYS, MAX_ITEMS
        )
        saved = await repo.waiting(conn, who.workspace_id, ("saved",), SAVED_DAYS, MAX_ITEMS)
        prefs = await default_preferences(conn, kek, who.workspace_id)
        legal = await legal_reconfirm(conn, who.workspace_id)
        rows: list[dict[str, Any]] = []
        if prefs is not None:
            words = [word for title in prefs.get("titles") or [] for word in title.split()]
            since = datetime.now(UTC) - NEW_FOR
            rows = await fresh_jobs(conn, who.workspace_id, since, words, CANDIDATES)
    matches = strong_matches([job_card(row, None, prefs) for row in rows])
    horizon = datetime.now(UTC) + SOON
    rounds = await interviews(pool, kek, who, upcoming=True, limit=50)
    soon = [item for item in rounds.items if item.starts_at <= horizon]
    # Debriefs are opened here, inside the person's own request, and never kept.
    # shortcut: only the PAST_ROUNDS latest ended rounds are looked at; page through when needed.
    past = (await interviews(pool, kek, who, upcoming=False, limit=PAST_ROUNDS)).items
    now = datetime.now(UTC)
    ask = [item for item in past if asks_for_questions(item, now)]
    # shortcut: users.time_zone is not on main yet (branch feature/time-zone); pass
    # clock.person_zone(conn, who.user_id) here when it lands.
    reviews = reviews_due(past, now, ZoneInfo("UTC"))
    return TodayOut(
        follow_ups_due=[_item(row) for row in due],
        new_matches=matches[:MAX_MATCHES],
        saved_not_applied=[_item(row) for row in saved],
        interviews_soon=soon[:MAX_ITEMS],
        debriefs_due=ask[:MAX_ITEMS],
        reviews_due=reviews[:MAX_ITEMS],
        legal_reconfirm=legal,
        counts=TodayCounts(
            follow_ups_due=_total(due),
            new_matches=len(matches),
            saved_not_applied=_total(saved),
            interviews_soon=len(soon),
            debriefs_due=len(ask),
            reviews_due=len(reviews),
        ),
    )


def strong_matches(cards: list[JobCard]) -> list[JobCard]:
    """Excellent or good fit, best score first, then the newest."""
    strong = [card for card in cards if card.fit is not None and card.fit.label in STRONG]
    return sorted(
        strong, key=lambda c: (-(c.fit.score if c.fit else 0), -c.first_seen_at.timestamp())
    )


def _item(row: dict[str, Any]) -> TodayApplication:
    days = (datetime.now(UTC) - row["stage_changed_at"]).days
    company = row["company_name"] or "the company"
    return TodayApplication(
        id=row["id"],
        job_id=row["job_id"],
        job_title=row["job_title"],
        company_name=row["company_name"],
        stage=row["stage"],
        waiting_since=row["stage_changed_at"],
        days_waiting=days,
        next_step=NEXT_STEP[row["stage"]].format(company=company, days=days),
    )


def _total(rows: list[dict[str, Any]]) -> int:
    return int(rows[0]["total"]) if rows else 0

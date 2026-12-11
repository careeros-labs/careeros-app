"""Today: what the person should do now, in one answer.

Follow-ups: exactly the "follow_up" items of the follow-ups module (its one rule: the person's own
wait, a follow-up sent or a reply answers it, a snooze moves it), so Today and Applications always
show the same ones. New matches:
open jobs first seen in the last day with an excellent or good fit that the person has not saved
yet. Saved jobs waiting: saved SAVED_DAYS or more ago and still only saved. Closed jobs never
show: there is nothing left to do for them.
"""

import random
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api import activity
from careeros_api.followups import FollowUpOut, follow_ups_due
from careeros_api.identity import Principal
from careeros_api.interviews.after import nudges
from careeros_api.interviews.review import asks_for_questions, reviews_due
from careeros_api.interviews.schemas import RoundNudge
from careeros_api.interviews.service import interviews
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.schemas import JobCard
from careeros_api.jobs.service import job_card
from careeros_api.platform.clock import local_today, person_zone
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences, legal_reconfirm
from careeros_api.today import repo
from careeros_api.today.schemas import TodayApplication, TodayCounts, TodayDifferentSlot, TodayOut

SAVED_DAYS = 3
MAX_ITEMS = 7  # the decision inbox shows at most 7 cards
MAX_MATCHES = 5  # Today shows at most 5 job cards
STRONG = ("excellent", "good")
CONTRACT_TYPES = {"contract", "contract_to_hire"}
# W-2 alone is not a sign of contract work: full-time employees are paid on W-2 too.
CONTRACT_TERMS = {"c2c", "1099", "corp_to_corp_ok"}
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


async def today(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, *, log_shown: bool = True
) -> TodayOut:
    """log_shown: False when nobody is looking (the daily digest), so no impressions are logged."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        everything_due = await follow_ups_due(
            conn, who.workspace_id, who.user_id, datetime.now(UTC).date()
        )
        due = [item for item in everything_due if item.reason == "follow_up"]
        saved = await repo.waiting(conn, who.workspace_id, ("saved",), SAVED_DAYS, MAX_ITEMS)
        legal = await legal_reconfirm(conn, who.workspace_id)
        _, _, matches = await _new_jobs(conn, kek, who)
        if matches and log_shown:
            await activity.jobs_shown(conn, "today", [card.id for card in matches[:MAX_MATCHES]])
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
    round_nudges = sorted(
        (
            RoundNudge(round_id=item.id, kind=n.kind, due_on=n.due_on, job=item.job)
            for item in past
            for n in nudges(item, now)
        ),
        key=lambda n: n.due_on,
    )
    return TodayOut(
        follow_ups_due=[_follow_up(item) for item in due[:MAX_ITEMS]],
        new_matches=matches[:MAX_MATCHES],
        saved_not_applied=[_item(row) for row in saved],
        interviews_soon=soon[:MAX_ITEMS],
        debriefs_due=ask[:MAX_ITEMS],
        reviews_due=reviews[:MAX_ITEMS],
        round_nudges=round_nudges[:MAX_ITEMS],
        legal_reconfirm=legal,
        counts=TodayCounts(
            follow_ups_due=len(due),
            new_matches=len(matches),
            saved_not_applied=_total(saved),
            interviews_soon=len(soon),
            maybe_ghosted=sum(item.reason == "maybe_ghosted" for item in everything_due),
            debriefs_due=len(ask),
            reviews_due=len(reviews),
        ),
    )


async def _new_jobs(
    conn: AsyncConnection, kek: Kek, who: Principal
) -> tuple[dict[str, Any] | None, list[JobCard], list[JobCard]]:
    """The preferences, the last day's new cards, and the strong matches among them."""
    prefs = await default_preferences(conn, kek, who.workspace_id)
    rows: list[dict[str, Any]] = []
    if prefs is not None:
        words = [word for title in prefs.get("titles") or [] for word in title.split()]
        since = datetime.now(UTC) - NEW_FOR
        rows = await fresh_jobs(conn, who.workspace_id, since, words, CANDIDATES)
    cards = [job_card(row, None, prefs) for row in rows]
    matches = strong_matches(
        cards,
        contract_first=bool(CONTRACT_TYPES & set((prefs or {}).get("employment_types") or ())),
    )
    return prefs, cards, matches


async def something_different(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> TodayDifferentSlot | None:
    """One new job that is not a strong match, at a random place in the shown list. The pick is
    seeded by person and day, so a refresh does not move it. Logged as shown (CO-EVAL-04)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        _, cards, matches = await _new_jobs(conn, kek, who)
        strong = {card.id for card in matches}
        others = sorted((card for card in cards if card.id not in strong), key=lambda c: str(c.id))
        if not others:
            return None
        now = datetime.now(UTC)
        zone = await person_zone(conn, who.user_id)
        which, position = pick_different(
            len(others), len(matches), who.user_id, local_today(zone, now)
        )
        slot = TodayDifferentSlot(job=others[which], position=position)
        # One impression a day for the same job, however often the page asks.
        await activity.different_shown(
            conn, slot.job.id, slot.position, datetime.combine(local_today(zone, now), time(), zone)
        )
        return slot


def pick_different(count: int, strong_count: int, user_id: UUID, day: date) -> tuple[int, int]:
    """(which of `count` jobs, 1-based place). The same person on the same local day always gets
    the same answer."""
    rng = random.Random(f"{user_id}{day}")  # noqa: S311 (not a secret)
    return rng.randrange(count), rng.randint(1, min(strong_count, MAX_MATCHES) + 1)


def is_contract(card: JobCard) -> bool:
    """The posting itself says contract (or contract-to-hire) or names a tax term to work under."""
    kinds = set(card.employment_type.value or ()) & CONTRACT_TYPES
    return bool(kinds or set(card.tax_terms.value or ()) & CONTRACT_TERMS)


def strong_matches(cards: list[JobCard], contract_first: bool = False) -> list[JobCard]:
    """Excellent or good fit, best score first, then the newest. For someone who takes contract
    work, confirmed contract jobs come first (a full-time job is still here, just after them)."""
    strong = [card for card in cards if card.fit is not None and card.fit.label in STRONG]
    return sorted(
        strong,
        key=lambda c: (
            not (contract_first and is_contract(c)),
            -(c.fit.score if c.fit else 0),
            -c.first_seen_at.timestamp(),
        ),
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


def _follow_up(item: FollowUpOut) -> TodayApplication:
    return _item(
        {
            "id": item.application_id,
            "job_id": item.job.id,
            "job_title": item.job.title,
            "company_name": item.job.company_name,
            "stage": item.stage,
            "stage_changed_at": item.last_activity_at,
        }
    )


def _total(rows: list[dict[str, Any]]) -> int:
    return int(rows[0]["total"]) if rows else 0

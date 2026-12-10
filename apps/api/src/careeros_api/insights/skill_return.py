"""Skill return: how many more of the recent jobs would be strong matches if the person's profile
had one more skill, backed by a proven story. Like what-if, it scores a copy of the default
profile's preferences with the same fit and Today rules and never saves; the story stays the
person's own step in the evidence bank."""

import copy
import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, get_args

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.service import evidence_out, evidence_rows, proof_for
from careeros_api.identity import Principal
from careeros_api.insights.schemas import SkillReturnOut, SkillReturnTerm
from careeros_api.insights.whatif import EXAMPLES
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.schemas import JobCard, Money, PayOut
from careeros_api.jobs.service import job_card
from careeros_api.matching.fit import floor_terms
from careeros_api.matching.skills import known_skills
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError
from careeros_api.profile import default_preferences
from careeros_api.profile.schemas import FloorTaxTerm, RateFloor
from careeros_api.today.service import CANDIDATES, strong_matches

# Two months: a skill pays off over months, and one week holds too few jobs naming it.
WINDOW = timedelta(days=60)
MEDIAN_FROM = 30  # the house small-number rule: no typical value from fewer than 30 cases
CENT = Decimal("0.01")


class UnknownSkillError(AppError):
    status = 422
    code = "validation_failed"
    message = "That skill is not in our skills list yet. Try another name for it."


def dictionary_name(skill: str) -> str:
    found = {s.casefold(): s for s in known_skills()}.get(" ".join(skill.casefold().split()))
    if found is None:
        raise UnknownSkillError
    return found


def hourly_usd(pay: PayOut | None) -> Decimal | None:
    """The middle of a stated hourly USD rate (80-90/hr -> 85); None for any other pay."""
    stated = [m for m in (pay.min, pay.max) if m] if pay else []
    if not stated or any((m.currency, m.period) != ("USD", "hour") for m in stated):
        return None
    return sum((Decimal(m.amount) for m in stated), Decimal(0)) / len(stated)


async def skill_return(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, asked: str
) -> SkillReturnOut:
    skill = dictionary_name(asked)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        rows = await evidence_rows(conn, who)
        dek = await crypto.data_key(conn, kek, who.user_id) if rows else b""
        jobs: list[dict[str, Any]] = []
        if prefs is not None:
            words = [word for title in prefs.get("titles") or [] for word in title.split()]
            since = datetime.now(UTC) - WINDOW
            jobs = await fresh_jobs(conn, who.workspace_id, since, words, CANDIDATES)
    listed = [s for s in (prefs or {}).get("skills") or [] if isinstance(s, str)]
    proven = proof_for([skill], [evidence_out(dek, who, row) for row in rows], listed)[0]
    extra: list[JobCard] = []
    if prefs is not None and proven != "proven":
        # Pure CPU over up to CANDIDATES jobs: off the event loop, so other requests keep moving.
        extra = await anyio.to_thread.run_sync(_extra, prefs, listed, skill, jobs)
    rated = [(card, r) for card in extra if (r := hourly_usd(card.pay)) is not None]
    by_term: dict[str, list[Decimal]] = defaultdict(list)
    unstated = 0
    for card, rate in rated:
        terms = floor_terms(card.model_dump(mode="json", include={"tax_terms", "employment_type"}))
        unstated += not terms
        for term in terms:
            by_term[term].append(rate)
    floors = {
        f["tax_term"]: RateFloor.model_validate(f)
        for f in (prefs or {}).get("rate_floors") or []
        if (f.get("currency"), f.get("period")) == ("USD", "hour")
    }
    return SkillReturnOut(
        skill=skill,
        days=WINDOW.days,
        looked_at=len(jobs),
        capped=len(jobs) >= CANDIDATES,
        already_proven=proven == "proven",
        listed=any(s.casefold() == skill.casefold() for s in listed),
        more=len(extra),
        examples=[card.title for card in extra[:EXAMPLES]],
        with_pay=sum(card.pay is not None for card in extra),
        hourly=len(rated),
        by_term=[
            SkillReturnTerm(
                tax_term=term,
                hourly=len(by_term[term]),
                median_hourly=_median(by_term[term]),
                your_floor=floors.get(term),
            )
            for term in get_args(FloorTaxTerm)
            if by_term[term]
        ],
        unstated=unstated,
    )


def _extra(
    prefs: dict[str, Any], listed: list[str], skill: str, jobs: list[dict[str, Any]]
) -> list[JobCard]:
    """Jobs strong with the skill but not without it; a skill listed but unproven shows what it
    brings too."""
    without = copy.deepcopy(prefs)
    without["skills"] = [s for s in listed if s.casefold() != skill.casefold()]
    have = {c.id for c in strong_matches([job_card(row, None, without) for row in jobs])}
    with_it = {**without, "skills": [*without["skills"], skill]}
    cards = strong_matches([job_card(row, None, with_it) for row in jobs])
    return [card for card in cards if card.id not in have]


def _median(rates: list[Decimal]) -> Money | None:
    if len(rates) < MEDIAN_FROM:
        return None
    return Money(amount=str(statistics.median(rates).quantize(CENT)), currency="USD", period="hour")

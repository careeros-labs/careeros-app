"""What autopilot may do, fixed in code: a safety guard, so it is never a setting or a rule file.

AI and the worker only propose; this table decides. observe and prepare may run on their own,
approval needs the user's own click, never is done by nobody. Adapted from the old CareerOS
autoapply engine (POLICY, the caps and the stop rules).
"""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Literal

from careeros_api.autopilot.schemas import AutopilotSettingsIn, RunState
from careeros_api.jobs.schemas import JobCard

Level = Literal["observe", "prepare", "approval", "never"]
Actor = Literal["user", "worker", "ai"]

POLICY: dict[str, Level] = {
    "read_job_board": "observe",
    "score_job": "observe",
    "prepare_application": "prepare",
    "submit_application": "approval",
    "send_email": "approval",
    "upload_document": "approval",
    "live_submit": "never",
    "solve_captcha": "never",
    "type_password": "never",
    "use_linkedin_account": "never",
}
NEVER = tuple(action for action, level in POLICY.items() if level == "never")
NEEDS_CLICK = tuple(action for action, level in POLICY.items() if level == "approval")

FIT_RANK = {"low": 0, "fair": 1, "good": 2, "excellent": 3}
# The job's own tax-term words, grouped into the three a person can allow.
TAX_GROUP = {"w2": "w2", "w2_only": "w2", "c2c": "c2c", "corp_to_corp_ok": "c2c", "1099": "1099"}
# Facts that make the form ask a legal question; CareerOS never answers those for the user.
SENSITIVE = {
    "citizenship": "citizenship",
    "clearance": "a security clearance",
    "export_control": "export control",
}


def authorize(action: str, *, by: Actor, clicked: bool) -> str | None:
    """None when allowed, else why not. An action missing from POLICY is refused."""
    level = POLICY.get(action, "never")
    if level in ("observe", "prepare"):
        return None
    if level == "approval" and by == "user" and clicked:
        return None
    if level == "never":
        return "CareerOS never does this."
    return "This needs your own click; CareerOS can only prepare it."


def eligible(card: JobCard, settings: AutopilotSettingsIn, now: datetime) -> bool:
    """Open, fit at or above the minimum, posted recently, and on an allowed tax term."""
    if card.closed or card.fit is None:
        return False
    if FIT_RANK[card.fit.label] < FIT_RANK[settings.min_fit]:
        return False
    if (card.posted_at or card.first_seen_at) < now - timedelta(days=settings.max_age_days):
        return False
    if not settings.tax_terms:
        return True
    stated = {TAX_GROUP.get(term) for term in card.tax_terms.value or []}
    return bool(stated & set(settings.tax_terms))


def blocked(card: JobCard) -> str | None:
    """A reason never to prepare this job, or None."""
    scam = next((flag for flag in card.quality_flags if flag.level == "high"), None)
    if scam is not None:
        return (
            f"Blocked: possible scam. {scam.reason} The posting says: “{scam.quote}”. "
            "Check the employer yourself."
        )
    if company_key(card) is None:
        return "Blocked: the company is hidden. CareerOS never applies without knowing who to."
    return None


def company_key(card: JobCard) -> str | None:
    if card.company is not None:
        return str(card.company.id)
    name = card.company_as_given.value
    return name.strip().lower() if name else None


WAITS = "This one waits for another day."


def pick(
    cards: list[JobCard],
    settings: AutopilotSettingsIn,
    *,
    used_today: int,
    by_company: Counter[str],
    held: list[tuple[JobCard, str]] | None = None,
) -> tuple[list[JobCard], str | None]:
    """In the given order, within the daily and per-company caps, one posting per opening.
    Returns the picked cards and, when a cap held some back, why; `held` gets each held card."""
    picked: list[JobCard] = []
    openings: set[Any] = set()
    note = None
    later = held if held is not None else []
    for n, card in enumerate(cards):
        if used_today + len(picked) >= settings.daily_cap:
            why = f"Daily cap: at most {settings.daily_cap} a day. {WAITS}"
            later.extend((rest, why) for rest in cards[n:])
            return picked, f"Daily cap reached: at most {settings.daily_cap} a day."
        key = company_key(card) or ""
        if by_company[key] >= settings.company_cap:
            note = (
                "Some jobs wait for another day: "
                f"at most {settings.company_cap} a day at one company."
            )
            later.append((card, f"At most {settings.company_cap} a day at one company. {WAITS}"))
            continue
        if card.requisition is not None:
            if card.requisition.id in openings:
                later.append((card, "Another posting of the same opening is already planned."))
                continue
            openings.add(card.requisition.id)
        by_company[key] += 1
        picked.append(card)
    return picked, note


def first_step(card: JobCard, facts: dict[str, Any]) -> tuple[RunState, str]:
    """No browser fills forms yet, so a run's check is this: may the user simply go and apply?"""
    if not card.apply_url:
        return "needs_you", "This job has no apply link. Open the job and find where to apply."
    asked = [words for name, words in SENSITIVE.items() if _known(facts.get(name))]
    if asked:
        return "needs_you", (
            f"The form may ask about {' and '.join(asked)}. CareerOS never answers legal "
            "questions for you: answer them yourself, then submit."
        )
    return "ready_for_you", "Use Open to apply myself, check the form and submit it yourself."


def _known(stored: Any) -> bool:
    return isinstance(stored, dict) and stored.get("value") not in (None, "unknown")

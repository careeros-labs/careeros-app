"""Score one job against one profile's preferences.

Each part is "match", "miss" or "check". Check means we do not know (the job did not say), which
never drops a job: it scores halfway and tells the user to look. A hard conflict caps the score at
Low, with the posting's own words as the reason, and the job stays in the list: the person's work
status does not fit (eligibility), or the posting offers only an employment type, tax term or
workplace the person does not take. A job one level outside
the person's range is a check, two or more levels out a miss. Keywords (skills) stay
under 20% of the total, so a keyword list alone is never a fit.
"""

import json
import re
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any, Literal, get_args

from careeros_api.matching.eligibility import eligibility
from careeros_api.matching.skills import has_skill

Status = Literal["match", "miss", "check"]
Fact = Literal[
    "title", "skills", "employment_type", "tax_terms", "workplace", "pay", "eligibility", "level"
]
# The one ordered ladder, lowest first; a level range is set on it. Lead, architect, manager,
# director and executive name another track (people or design, not a step above principal), so a
# job with one of them is a check, never a match or a miss.
LadderLevel = Literal[
    "internship", "entry_level", "junior", "mid_level", "senior", "staff", "principal"
]
LADDER: tuple[str, ...] = get_args(LadderLevel)
Label = Literal["excellent", "good", "fair", "low"]
WEIGHTS_FILE = Path(__file__).resolve().parents[3] / "rules" / "weights.json"
_WORD = re.compile(r"[a-z0-9+#.]+")
BLOCKERS = ("eligibility", "employment_type", "tax_terms", "workplace")
# The share of its weight a part earns; the score and the parts' points both read it.
VALUE: dict[Status, float] = {"match": 1.0, "check": 0.5, "miss": 0.0}
# The limiting word right next to a tax term: "C2C only", "only C2C", "no W2".
_TERM = r"(?:c2c|corp[- ]to[- ]corp|w-?2|1099)"
_PLAIN_LIMIT = re.compile(
    rf"\b(?:only|no|not|without)\s+{_TERM}\b"
    rf"|\b{_TERM}(?:\s+(?:candidates?|contractors?|consultants?))?\s+only\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FitPart:
    name: Fact
    status: Status
    reason: str
    # A miss that caps the score: the posting plainly refuses what the person needs.
    hard: bool = False
    # Whole points this part earned of its max; set by score(), all parts' points sum to the score.
    points: int = 0
    max: int = 0


@dataclass(frozen=True)
class FitResult:
    score: int
    label: Label
    parts: tuple[FitPart, ...]
    cap: int = 0  # the points a blocker took away (0 or below): sum of part points + cap = score


@cache
def weights() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(WEIGHTS_FILE.read_text())
    return data


def score(prefs: dict[str, Any], title: str, text: str, facts: dict[str, Any]) -> FitResult:
    """prefs = the profile's Preferences as JSON; facts = the job's API facts (unknown = None),
    with the posting's work_authorization facts for eligibility."""
    allowed = eligibility(prefs.get("work_status"), facts)
    parts: tuple[FitPart, ...] = (
        _title(prefs.get("titles") or [], title),
        _skills(prefs.get("skills") or [], f"{title}\n{text}"),
        _overlap(
            "employment_type", prefs.get("employment_types") or [], facts.get("employment_type")
        ),
        _overlap("tax_terms", prefs.get("tax_terms") or [], facts.get("tax_terms")),
        _workplace(prefs.get("workplace"), facts.get("workplace"), facts.get("workplace_quote")),
        _pay(prefs.get("rate_floors"), facts),
        FitPart("eligibility", allowed.status, allowed.reason, hard=True),
    )
    level = _level(prefs.get("level_floor"), prefs.get("level_ceiling"), facts.get("level"))
    # An optional range only adds signal when set; unset, it is left out of the total.
    parts += (level,) if level else ()
    rules = weights()
    total = sum(rules["parts"][p.name] * VALUE[p.status] for p in parts)
    possible = sum(rules["parts"][p.name] for p in parts)
    points = int(total * 100 / possible + 0.5)  # half up: 72.5 shows as 73
    parts = _split(parts, points, rules["parts"], possible)
    uncapped = points
    # One cap, with the weightiest reason: a job the person cannot take before a type they excluded.
    blocker = next(
        (p for name in BLOCKERS for p in parts if p.name == name and p.status == "miss" and p.hard),
        None,
    )
    if blocker is not None and points > rules["blocked_cap"]:
        points = rules["blocked_cap"]
        capped = replace(blocker, reason=f"Capped at {points}: {blocker.reason}")
        parts = tuple(capped if p is blocker else p for p in parts)
    label = _label(points, rules["labels"])
    return FitResult(score=points, label=label, parts=parts, cap=points - uncapped)


def _split(
    parts: tuple[FitPart, ...], points: int, weight: dict[str, int], possible: int
) -> tuple[FitPart, ...]:
    """Whole points per part that add up to the score, and maxes that add up to 100: the earned
    and the lost shares are each rounded by largest remainder, so earned <= max always holds."""
    earned = [Fraction(VALUE[p.status]) * weight[p.name] * 100 / possible for p in parts]
    lost = [
        Fraction(weight[p.name] * 100, possible) - e for e, p in zip(earned, parts, strict=True)
    ]
    won, gone = _round(earned, points), _round(lost, 100 - points)
    return tuple(replace(p, points=w, max=w + g) for p, w, g in zip(parts, won, gone, strict=True))


def _round(shares: list[Fraction], total: int) -> list[int]:
    """Largest remainder: floor each share, then +1 to the biggest remainders (earlier first)."""
    whole = [int(share) for share in shares]
    order = sorted(range(len(shares)), key=lambda i: shares[i] - whole[i], reverse=True)
    for i in order[: total - sum(whole)]:
        whole[i] += 1
    return whole


def _label(points: int, cuts: dict[str, int]) -> Label:
    if points >= cuts["excellent"]:
        return "excellent"
    if points >= cuts["good"]:
        return "good"
    return "fair" if points >= cuts["fair"] else "low"


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _title(wanted: list[str], title: str) -> FitPart:
    if not wanted:
        return FitPart("title", "check", "Add target titles to your profile.")
    have = _words(title)
    for target in wanted:
        need = _words(target)
        if need and len(need & have) / len(need) >= 0.6:
            return FitPart("title", "match", f"Title matches “{target}”.")
    return FitPart("title", "miss", "Title is not one of your target titles.")


def _skills(skills: list[str], text: str) -> FitPart:
    if not skills:
        return FitPart("skills", "check", "Add skills to your profile.")
    found = [s for s in skills if has_skill(s, text)]
    if not found:
        return FitPart("skills", "miss", "None of your skills are mentioned.")
    share = len(found) / min(len(skills), 8)
    status: Status = "match" if share >= 0.5 else "check"
    return FitPart("skills", status, f"Mentions {', '.join(found[:6])}.")


def _overlap(
    name: Literal["employment_type", "tax_terms"], wanted: list[str], fact: Any
) -> FitPart:
    stated = fact.get("value") if isinstance(fact, dict) else None
    quote = fact.get("quote") if isinstance(fact, dict) else None
    label = name.replace("_", " ")
    if not wanted:
        return FitPart(name, "check", f"Set the {label} you want.")
    if not stated:
        return FitPart(name, "check", f"The posting does not state the {label}.")
    # A posting's wording names a term: "W2 only" is W2, "C2C OK" is C2C ("no C2C" names none).
    named = {_FLOOR_FOR.get(t, t) for t in stated if t not in _REFUSALS}
    refused = {_REFUSALS[t] for t in stated if t in _REFUSALS}
    common = sorted(named & set(wanted))
    if common:
        return FitPart(name, "match", f"{label.capitalize()}: {', '.join(common)}.")
    if not named and not set(wanted) <= refused:
        return FitPart(name, "check", f"The posting does not say which {label} it offers.")
    said = f" (“{quote}”)" if quote else ""
    offered = ", ".join(sorted(named)) or f"not {', '.join(sorted(refused))}"
    # A job type always caps; a tax term only when the posting says it plainly ("C2C only",
    # "no W2"): a C2C rate alone does not refuse W2.
    hard = name == "employment_type" or bool(quote and _PLAIN_LIMIT.search(quote))
    return FitPart(
        name,
        "miss",
        f"{label.capitalize()} is {offered}{said}; you chose {', '.join(wanted)}.",
        hard=hard,
    )


def _workplace(wanted: str | None, stated: str | None, quote: str | None) -> FitPart:
    if not wanted or wanted == "onsite_or_remote":
        return FitPart(
            "workplace", "match" if stated else "check", "Any workplace is fine for you."
        )
    if not stated:
        return FitPart("workplace", "check", "The posting does not say remote, hybrid or onsite.")
    if wanted == "remote_only":
        if stated == "remote":
            return FitPart("workplace", "match", "Job is remote; you want remote only.")
        said = f"the posting says “{quote}”" if quote else f"the job board lists it as {stated}"
        return FitPart(
            "workplace", "miss", f"Job is {stated} ({said}); you want remote only.", hard=True
        )
    preferred = "remote" if wanted == "remote_preferred" else "onsite"
    return FitPart(
        "workplace",
        "match" if stated == preferred else "check",
        f"Job is {stated}; you prefer {preferred}.",
    )


def _level(floor: str | None, ceiling: str | None, fact: Any) -> FitPart | None:
    if not floor and not ceiling:
        return None
    stated = fact.get("value") if isinstance(fact, dict) else None
    if not stated:
        return FitPart("level", "check", "The title does not state a level.")
    low = LADDER.index(floor) if floor else 0
    high = LADDER.index(ceiling) if ceiling else len(LADDER) - 1
    wanted = _range_text(floor, ceiling)
    if stated not in LADDER:
        return FitPart(
            "level",
            "check",
            f"{stated.capitalize()} is on another track than the internship-to-principal"
            f" ladder; check it against your range: {wanted}.",
        )
    name, at = stated.replace("_", " "), LADDER.index(stated)
    if low <= at <= high:
        return FitPart("level", "match", f"Level {name} is in your range: {wanted}.")
    steps = low - at if at < low else at - high
    side = "below" if at < low else "above"
    return FitPart(
        "level",
        "check" if steps == 1 else "miss",
        f"Level {name} is {steps} step{'s' * (steps > 1)} {side} your range: {wanted}.",
    )


def _range_text(floor: str | None, ceiling: str | None) -> str:
    low, high = (v.replace("_", " ") if v else None for v in (floor, ceiling))
    if not high:
        return f"{low} and up"
    if not low:
        return f"up to {high}"
    return low if low == high else f"{low} to {high}"


# A job's tax terms map to the floor the user set for that way of being paid.
_REFUSALS = {"no_c2c": "c2c", "no_w2": "w2"}
_FLOOR_FOR = {"c2c": "c2c", "corp_to_corp_ok": "c2c", "w2": "w2", "w2_only": "w2", "1099": "1099"}
NEAR_MISS = Decimal("0.9")  # up to 10% under the floor is "check", not "miss"


def _pay(floors: Any, facts: dict[str, Any]) -> FitPart:
    if not floors:
        return FitPart("pay", "check", "Set your minimum rate per tax type to compare pay.")
    pay = facts.get("pay")
    top = (pay.get("max") or pay.get("min")) if isinstance(pay, dict) else None
    if not isinstance(top, dict):
        return FitPart("pay", "check", "The posting does not state pay.")
    by_term = {floor["tax_term"]: floor for floor in floors if isinstance(floor, dict)}
    applicable = [by_term[t] for t in _job_terms(facts) if t in by_term]
    if not applicable:
        return FitPart(
            "pay", "check", "No minimum set for this job's tax type, or the type is not stated."
        )
    results = [_compare(top, floor) for floor in applicable]
    for status in ("match", "check", "miss"):
        found = next((part for part in results if part.status == status), None)
        if found:
            return found
    return results[0]


def _job_terms(facts: dict[str, Any]) -> list[str]:
    tax = facts.get("tax_terms")
    stated = tax.get("value") if isinstance(tax, dict) else None
    terms = sorted({_FLOOR_FOR[t] for t in stated or [] if t in _FLOOR_FOR})
    employment = facts.get("employment_type")
    kinds = employment.get("value") if isinstance(employment, dict) else None
    if not terms and kinds and "full_time" in kinds:
        terms = ["full_time"]
    return terms


def _compare(top: dict[str, Any], floor: dict[str, Any]) -> FitPart:
    term = str(floor.get("tax_term", "")).upper().replace("_", "-")
    if (top.get("currency"), top.get("period")) != (floor.get("currency"), floor.get("period")):
        return FitPart(
            "pay",
            "check",
            f"Pay is stated in a different currency or period than your {term} floor.",
        )
    try:
        offered, minimum = Decimal(str(top["amount"])), Decimal(str(floor["amount"]))
    except InvalidOperation, KeyError:
        return FitPart("pay", "check", "Pay could not be compared.")
    period = floor.get("period")
    if offered >= minimum:
        return FitPart(
            "pay", "match", f"Pays up to {offered} {top['currency']} per {period}, {term}."
        )
    if offered >= minimum * NEAR_MISS:
        return FitPart(
            "pay", "check", f"Pays up to {offered}, near your {term} floor of {minimum}."
        )
    return FitPart(
        "pay", "miss", f"Pays up to {offered}; your {term} floor is {minimum} per {period}."
    )

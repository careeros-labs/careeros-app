"""Score one job against one profile's preferences.

Each part is "match", "miss" or "check". Check means we do not know (the job did not say), which
never drops a job: it scores halfway and tells the user to look. An excluded employment type caps
the score. Keywords (skills) stay under 20% of the total, so a keyword list alone is never a fit.
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Any, Literal

Status = Literal["match", "miss", "check"]
Label = Literal["excellent", "good", "fair", "low"]
WEIGHTS_FILE = Path(__file__).resolve().parents[3] / "rules" / "weights.json"
_WORD = re.compile(r"[a-z0-9+#.]+")


@dataclass(frozen=True)
class FitPart:
    name: str
    status: Status
    reason: str


@dataclass(frozen=True)
class FitResult:
    score: int
    label: Label
    parts: tuple[FitPart, ...]


@cache
def weights() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(WEIGHTS_FILE.read_text())
    return data


def score(prefs: dict[str, Any], title: str, text: str, facts: dict[str, Any]) -> FitResult:
    """prefs = the profile's Preferences as JSON; facts = the job's API facts (unknown = None)."""
    parts = (
        _title(prefs.get("titles") or [], title),
        _skills(prefs.get("skills") or [], f"{title}\n{text}"),
        _overlap(
            "employment_type", prefs.get("employment_types") or [], facts.get("employment_type")
        ),
        _overlap("tax_terms", prefs.get("tax_terms") or [], facts.get("tax_terms")),
        _workplace(prefs.get("workplace"), facts.get("workplace")),
        _pay(prefs.get("rate_floor"), facts.get("pay")),
    )
    rules = weights()
    value = {"match": 1.0, "check": 0.5, "miss": 0.0}
    total = sum(rules["parts"][p.name] * value[p.status] for p in parts)
    points = int(total * 100 / sum(rules["parts"].values()) + 0.5)  # half up: 72.5 shows as 73
    if any(p.name == "employment_type" and p.status == "miss" for p in parts):
        points = min(points, rules["blocked_cap"])
    return FitResult(score=points, label=_label(points, rules["labels"]), parts=parts)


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
    have = _words(text)
    found = [s for s in skills if _words(s) and _words(s) <= have]
    if not found:
        return FitPart("skills", "miss", "None of your skills are mentioned.")
    share = len(found) / min(len(skills), 8)
    status: Status = "match" if share >= 0.5 else "check"
    return FitPart("skills", status, f"Mentions {', '.join(found[:6])}.")


def _overlap(name: str, wanted: list[str], fact: Any) -> FitPart:
    stated = fact.get("value") if isinstance(fact, dict) else None
    label = name.replace("_", " ")
    if not wanted:
        return FitPart(name, "check", f"Set the {label} you want.")
    if not stated:
        return FitPart(name, "check", f"The posting does not state the {label}.")
    common = sorted(set(stated) & set(wanted))
    if common:
        return FitPart(name, "match", f"{label.capitalize()}: {', '.join(common)}.")
    return FitPart(
        name, "miss", f"{label.capitalize()} is {', '.join(stated)}; you chose {', '.join(wanted)}."
    )


def _workplace(wanted: str | None, stated: str | None) -> FitPart:
    if not wanted or wanted == "onsite_or_remote":
        return FitPart(
            "workplace", "match" if stated else "check", "Any workplace is fine for you."
        )
    if not stated:
        return FitPart("workplace", "check", "The posting does not say remote, hybrid or onsite.")
    if wanted == "remote_only":
        status: Status = "match" if stated == "remote" else "miss"
        return FitPart("workplace", status, f"Job is {stated}; you want remote only.")
    preferred = "remote" if wanted == "remote_preferred" else "onsite"
    return FitPart(
        "workplace",
        "match" if stated == preferred else "check",
        f"Job is {stated}; you prefer {preferred}.",
    )


def _pay(floor: Any, pay: Any) -> FitPart:
    if not isinstance(floor, dict):
        return FitPart("pay", "check", "Set your minimum rate to compare pay.")
    top = pay.get("max") or pay.get("min") if isinstance(pay, dict) else None
    if not isinstance(top, dict):
        return FitPart("pay", "check", "The posting does not state pay.")
    if (top.get("currency"), top.get("period")) != (floor.get("currency"), floor.get("period")):
        return FitPart("pay", "check", "Pay is stated in a different currency or period.")
    try:
        offered, minimum = Decimal(str(top["amount"])), Decimal(str(floor["amount"]))
    except InvalidOperation, KeyError:
        return FitPart("pay", "check", "Pay could not be compared.")
    period = floor.get("period")
    if offered >= minimum:
        return FitPart("pay", "match", f"Pays up to {offered} {top['currency']} per {period}.")
    return FitPart("pay", "miss", f"Pays up to {offered}; your minimum is {minimum} per {period}.")

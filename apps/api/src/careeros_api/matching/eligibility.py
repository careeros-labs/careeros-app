"""Can this person take this job? Their own work status against what the posting says.

General information from the posting and a dated rules table (rules/work_status_us.json), never a
legal judgement. Unknown is "check", never "match": a match needs a stated fact that fits (a job
type or a citizenship limit). When rules or facts disagree, the answer is "check".
Ported from the old CareerOS careeros/jobs/workauth.py (_verdict) and its tests.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

from careeros_api.platform.rules_release import released_text

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "work_status_us.json"
WorkStatus = Literal["citizen", "green_card", "h1b", "opt", "stem_opt", "h4_ead", "other"]
# Under "other": a TN or E-3 visa, which has its own grace clock. Kept apart so WorkStatus (an
# output enum) gains no value.
WorkStatusDetail = Literal["tn", "e3"]

# The job's tax terms and employment types, as the rules table's job types. Other words
# (contract, part_time, no_c2c, ...) do not say how the person is paid, so they decide nothing.
_TYPE_OF = {
    "full_time": "fulltime",
    "contract_to_hire": "c2h",
    "w2": "w2",
    "w2_only": "w2",
    "c2c": "c2c",
    "corp_to_corp_ok": "c2c",
    "1099": "1099",
}
_WHO = {
    "usc": "US citizens",
    "usc_gc": "US citizens and green card holders",
    "us_person": "U.S. persons",
}


# A refusal that names another visa and not the H-1B ("not available for OPT candidates").
_OTHER_VISA = re.compile(r"\b(?:opt|cpt|f-?1|stem|tn|l-?1|e-?3|j-?1|o-?1|h-?4)\b", re.IGNORECASE)
_H1B = re.compile(r"\bh-?1-?b", re.IGNORECASE)
# "for TN or any other visa" refuses every visa, the H-1B too.
_ANY_VISA = re.compile(r"\b(?:any|all)\s+(?:other\s+)?(?:work\s+)?visas?\b", re.IGNORECASE)


@dataclass(frozen=True)
class Eligibility:
    status: Literal["match", "check", "miss"]
    reason: str


@cache  # the shipped file only, one copy per process
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(released_text(RULES_FILE))
    return data


def eligibility(status: str | None, facts: dict[str, Any]) -> Eligibility:
    """status = the person's work status (None = not set); facts = the job's facts, with the
    posting's work_authorization facts (stored {"value": "unknown"} and API null both mean unknown).
    """
    table = rules()
    if status is None or status not in table["rules"]:
        return Eligibility("check", "Add your work status to see if you can take this job.")
    label = table["statuses"][status]
    auth = facts.get("work_authorization") or {}
    need, quote = _fact(auth, "citizenship")
    if need not in table["citizenship_ok"]:
        need = None
    elif status not in table["citizenship_ok"][need]:
        limit = f"The posting limits hiring to {_WHO[need]}{_said(quote)}"
        if status == "other" or need == "us_person":  # "other" or a refugee may still qualify
            return Eligibility("check", f"{limit}; check if your work status ({label}) qualifies.")
        return Eligibility("miss", f"{limit}; your work status is {label}.")
    kinds = _job_types(facts)
    row = table["rules"][status]
    cells = [(name, row[k]) for k, name in table["job_types"].items() if k in kinds]
    if cells and all(cell["verdict"] == "not_allowed" for _, cell in cells):
        names = ", ".join(name for name, _ in cells)
        return Eligibility(
            "miss", f"{names} does not fit your work status ({label}): {cells[0][1]['reason']}"
        )
    sponsorship, said = _fact(auth, "sponsorship")
    # An H-1B moves to a new employer only if that employer files for them; a refusal in the
    # posting's own words closes the job. Other statuses can start now, so it stays a check.
    about_h1b = said is not None and bool(
        _H1B.search(said) or _ANY_VISA.search(said) or not _OTHER_VISA.search(said)
    )
    if status == "h1b" and sponsorship == "not_offered" and about_h1b:
        return Eligibility(
            "miss",
            f"The posting says “{said}”. Moving an H-1B to a new employer needs them to file a"
            " transfer petition, so this job is closed to you unless they will.",
        )
    unsure = [f"{name}: {cell['reason']}" for name, cell in cells if cell["verdict"] != "allowed"]
    unsure += _other_limits(status, label, auth, need)
    if unsure:
        return Eligibility("check", unsure[0])
    if cells:
        names = ", ".join(name for name, _ in cells)
        return Eligibility("match", f"Your work status ({label}) fits this job's terms: {names}.")
    if need:
        open_to = f"The posting is open to {_WHO[need]}"
        return Eligibility("match", f"{open_to}; your work status is {label}.")
    return Eligibility(
        "check", "The posting does not say the job type or who may be hired; check before applying."
    )


def _other_limits(status: str, label: str, auth: dict[str, Any], need: str | None) -> list[str]:
    """Clearance, export control and sponsorship: each is a reason to check, never a refusal
    (the posting may be wrong, and the person decides). An H-1B transfer refused in words is a
    miss, decided before this."""
    table = rules()
    found = []
    clearance, said = _fact(auth, "clearance")
    if clearance == "required":
        note = "" if status == "citizen" else " A US security clearance usually needs citizenship."
        found.append(f"Needs a security clearance you may not have{_said(said)}.{note}")
    export, said = _fact(auth, "export_control")
    us_person = status in table["citizenship_ok"]["us_person"]
    if export == "mentioned" and need is None and not us_person:
        found.append(
            f"The posting mentions export control{_said(said)}; such work may be limited to U.S."
            " persons (citizens, green card holders, refugees, asylees). Ask before you apply."
        )
    sponsorship, said = _fact(auth, "sponsorship")
    if sponsorship in ("not_offered", "unclear") and status in table["needs_sponsorship"]:
        says = f"says “{said}”" if said else "does not offer visa sponsorship"
        if status == "h1b":
            found.append(
                f"The posting {says}. Moving an H-1B to a new employer needs them to file a"
                " transfer petition; ask if they will before you apply."
            )
        else:
            found.append(
                f"You can work now on {label}, but the posting {says}, so this employer may not"
                " sponsor your visa later."
            )
    return found


def _fact(auth: dict[str, Any], name: str) -> tuple[Any, str | None]:
    fact = auth.get(name)
    if not isinstance(fact, dict):
        return None, None
    return fact.get("value"), fact.get("quote")


def _said(quote: str | None) -> str:
    return f" (“{quote}”)" if quote else ""


def _job_types(facts: dict[str, Any]) -> set[str]:
    stated: list[Any] = []
    for name in ("tax_terms", "employment_type"):
        fact = facts.get(name)
        value = fact.get("value") if isinstance(fact, dict) else None
        stated += value if isinstance(value, list) else []
    return {_TYPE_OF[v] for v in stated if v in _TYPE_OF}

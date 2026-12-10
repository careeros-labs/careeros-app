"""Is this job open to this person? The fit's eligibility rules (matching/eligibility.py), shown
as one plain answer. No rules of its own: it only names the state and picks the posting's quote."""

from datetime import date
from typing import Any, Literal

from careeros_api.jobs.schemas import OpenToYouOut
from careeros_api.matching.eligibility import eligibility, rules

_STATE: dict[str, Literal["open", "check", "not_open"]] = {
    "match": "open",
    "check": "check",
    "miss": "not_open",
}
LEGAL_NOTE = "Based on what you told us. Not legal advice: ask your DSO or an immigration lawyer."
_AUTH = ("citizenship", "clearance", "sponsorship", "export_control")
_TYPES = ("tax_terms", "employment_type")


def open_to_you(status: str | None, stored: dict[str, Any]) -> OpenToYouOut | None:
    """status = the person's work status; stored = the job's stored facts. None when the person
    has no (known) status: we never guess one."""
    if status is None or status not in rules()["rules"]:
        return None
    facts: dict[str, Any] = {k: stored.get(k) for k in _TYPES}
    for key, fact in facts.items():  # a board's field is stored as one string; read it as a list
        if isinstance(fact, dict) and isinstance(fact.get("value"), str):
            facts[key] = {**fact, "value": [fact["value"]]}
    facts["work_authorization"] = {k: stored.get(k) for k in _AUTH}
    result = eligibility(status, facts)
    quotes = {k: f["quote"] for k in (*_AUTH, *_TYPES) if (f := stored.get(k)) and f.get("quote")}
    # The quote the reason itself cites; a job-type refusal falls back to the type's own quote.
    said = next((q for q in quotes.values() if q in result.reason), None)
    if said is None and result.status == "miss":
        said = quotes.get("tax_terms") or quotes.get("employment_type")
    source = rules()["sources"][status]
    return OpenToYouOut(
        state=_STATE[result.status],
        reason=result.reason,
        quote=said,
        rule=source["name"],
        rule_link=source["url"],
        as_of=date.fromisoformat(rules()["checked"]),
        note=LEGAL_NOTE,
    )

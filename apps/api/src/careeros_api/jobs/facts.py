"""Turn what a source said into facts with proof. No proof means "unknown", never a guess."""

import hashlib
import json
import re
from typing import Any

from careeros_api.jobs.schemas import Pay, RawJob

SCHEMA_VERSION = 1
RULES_VERSION = "source-1"
UNKNOWN: dict[str, Any] = {"value": "unknown"}

_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}
# Whole words only: "International" must never read as "intern". First match wins.
_EMPLOYMENT = tuple(
    (re.compile(pattern, re.IGNORECASE), value)
    for pattern, value in (
        (r"\bcontract[- ]to[- ]hire\b", "contract_to_hire"),
        (r"\bcontract(or)?\b", "contract"),
        (r"\bintern(ship)?\b", "internship"),
        (r"\btemporary\b|\btemp\b", "temporary"),
        (r"\bpart[- ]?time\b", "part_time"),
        (r"\bfull[- ]?time\b", "full_time"),
    )
)
_REMOTE = re.compile(r"\bremote\b", re.IGNORECASE)
# "No remote", "Remote not available", "Non-remote": any of these words anywhere means no proof.
_NEGATED = re.compile(r"\b(no|not|non)\b", re.IGNORECASE)


def to_facts(job: RawJob) -> dict[str, Any]:
    return {
        "location": _given(list(job.locations)) if job.locations else UNKNOWN,
        "workplace": _workplace(job),
        "employment_type": _employment(job.employment),
        "pay": _pay(job.pay),
    }


def content_hash(job: RawJob) -> bytes:
    """Changes whenever anything we show about the job changes."""
    parts = [
        job.title,
        job.url,
        job.apply_url or "",
        job.text,
        json.dumps(to_facts(job), sort_keys=True),
    ]
    return hashlib.sha256("\x1f".join(parts).encode()).digest()


def _given(value: Any, quote: str | None = None) -> dict[str, Any]:
    return {"value": value, "quote": quote, "source": "source_field", "confidence": 1.0}


def _workplace(job: RawJob) -> dict[str, Any]:
    given = _WORKPLACE.get((job.workplace or "").strip().lower())
    if given:
        return _given(given, job.workplace_quote)
    remote_place = next(
        (loc for loc in job.locations if _REMOTE.search(loc) and not _NEGATED.search(loc)), None
    )
    if remote_place:
        return {"value": "remote", "quote": remote_place, "source": "rules", "confidence": 0.9}
    return UNKNOWN


def _employment(text: str | None) -> dict[str, Any]:
    for pattern, value in _EMPLOYMENT:
        if text and pattern.search(text):
            return _given(value, text)
    return UNKNOWN


def _pay(pay: Pay | None) -> dict[str, Any]:
    if pay is None or (pay.min is None and pay.max is None):
        return UNKNOWN
    value = {
        "min": None if pay.min is None else str(pay.min),
        "max": None if pay.max is None else str(pay.max),
        "currency": pay.currency or "unknown",
        "period": pay.period,
        "raw_text": pay.raw_text,
    }
    return _given(value, pay.raw_text or None)

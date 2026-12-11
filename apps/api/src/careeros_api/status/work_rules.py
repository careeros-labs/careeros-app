"""The released work-status matching file (rules/work_status_us.json), loaded once, and the small
adapter that gives matching the plain table it reads: a verdict per status and job type."""

import json
from functools import cache
from pathlib import Path
from typing import Any

from careeros_api.platform.rules_release import released_text

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "work_status_us.json"
# The file says allowed / conditional / blocked; matching says allowed / check / not_allowed.
_VERDICT = {"allowed": "allowed", "conditional": "check", "blocked": "not_allowed"}


@cache
def file() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(released_text(RULES_FILE))
    return data


def table(data: dict[str, Any]) -> dict[str, Any]:
    """Only a rule in force gives an answer (the file refuses an answer on any other rule), so a
    proposed or blocked rule in the file cannot change a verdict."""
    by_id = {r["id"]: r for r in data["rules"]}
    rows: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    for status in data["statuses"]:
        rows[status["code"]] = {
            kind: {
                "verdict": _VERDICT[cell["answer"]],
                "reason": cell["reason"],
                "source": by_id[cell["rule"]]["source"],
            }
            for kind, cell in status["work_types"].items()
        }
        # Every answer of a status comes from one rule; its page is the status's source.
        rule = by_id[next(iter(status["work_types"].values()))["rule"]]
        sources[status["code"]] = {"name": rule["source"], "url": rule["source_url"]}
    return {
        "_about": data["_about"],
        "jurisdiction": data["jurisdiction"],
        "checked": data["checked"],
        "sources": sources,
        "statuses": {s["code"]: s["label"] for s in data["statuses"]},
        "job_types": data["job_types"],
        "rules": rows,
        "needs_sponsorship": [s["code"] for s in data["statuses"] if s["needs_sponsorship"]],
        "citizenship_ok": data["citizenship_ok"],
    }

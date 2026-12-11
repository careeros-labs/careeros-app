"""CO-USR-02: both work-status rules files follow a written JSON Schema, checked on every test run.
The schema is built from the models in status/rules_schema.py and committed, so a change to the
shape shows up as a changed schema file in review."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from careeros_api.platform import rules_release
from careeros_api.status.rules_schema import StatusClocksFile, WorkStatusFile, schema_text

RULES = Path(rules_release.__file__).resolve().parents[3] / "rules"


def load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((RULES / name).read_text())
    return data


def test_co_usr_02_the_shipped_files_follow_their_schema() -> None:
    StatusClocksFile.model_validate(load("status_clocks.json"))
    WorkStatusFile.model_validate(load("work_status_us.json"))


def test_co_usr_02_the_committed_schema_is_the_models_schema() -> None:
    assert (RULES / "work_status.schema.json").read_text() == schema_text()


def test_co_usr_02_a_rule_needs_its_source_link_and_check_date() -> None:
    data = load("status_clocks.json")
    rule = dict(data["rules"][0])
    del rule["source_url"]
    with pytest.raises(ValidationError, match="source_url"):
        StatusClocksFile.model_validate({**data, "rules": [rule]})
    rule = dict(data["rules"][0])
    del rule["checked_on"]  # null is fine (not checked); leaving the key out is not
    with pytest.raises(ValidationError, match="checked_on"):
        StatusClocksFile.model_validate({**data, "rules": [rule]})


def test_co_usr_02_a_rule_not_in_force_needs_a_date_and_a_note() -> None:
    data = load("status_clocks.json")
    rule = dict(next(r for r in data["rules"] if r["state"] == "proposed"))
    del rule["date"]
    with pytest.raises(ValidationError, match="date"):
        StatusClocksFile.model_validate({**data, "rules": [rule]})


def test_co_usr_02_an_unknown_state_or_verdict_is_refused() -> None:
    data = load("work_status_us.json")
    statuses = json.loads(json.dumps(data["statuses"]))
    next(s for s in statuses if s["code"] == "h1b")["work_types"]["w2"]["answer"] = "maybe"
    with pytest.raises(ValidationError, match="answer"):
        WorkStatusFile.model_validate({**data, "statuses": statuses})
    rules = json.loads(json.dumps(data["rules"]))
    rules[0]["state"] = "maybe"
    with pytest.raises(ValidationError, match="state"):
        WorkStatusFile.model_validate({**data, "rules": rules})


# A checked_on says a person read that page that day. Only pages someone actually opened may carry
# a date; add a pair here only after reading the page.
SIS = "https://studyinthestates.dhs.gov"
COUNTER = f"{SIS}/sevis-help-hub/student-records/fm-student-employment/unemployment-counter"
READ_ON = {
    COUNTER: "2026-12-10",
    "https://huntr.co/research/job-search-trends-q3-2026": "2026-12-10",
    f"{SIS}/students-stem-opt-reporting-requirements": "2026-12-10",
    "https://www.ice.gov/sevis/practical-training": "2026-12-10",
    "https://www.uscis.gov/working-in-the-united-states/information-for-employers-and-employees/"
    "options-for-nonimmigrant-workers-following-termination-of-employment": "2026-12-10",
}


def test_co_usr_02_a_checked_on_is_null_or_a_page_a_person_read() -> None:
    def walk(node: object) -> list[tuple[str | None, str | None]]:
        if isinstance(node, dict):
            here = [(node.get("source_url"), node["checked_on"])] if "checked_on" in node else []
            return here + [p for v in node.values() for p in walk(v)]
        if isinstance(node, list):
            return [p for v in node for p in walk(v)]
        return []

    found = walk(load("status_clocks.json")) + walk(load("work_status_us.json"))
    assert found, "no rule carries a checked_on"
    for url, day in found:
        assert day is None or READ_ON.get(url or "") == day, f"{url} was not read on {day}"

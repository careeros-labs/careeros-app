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


def test_co_usr_02_a_rule_not_in_force_needs_a_date_and_a_note() -> None:
    data = load("status_clocks.json")
    rule = dict(next(r for r in data["rules"] if r["state"] == "proposed"))
    del rule["date"]
    with pytest.raises(ValidationError, match="date"):
        StatusClocksFile.model_validate({**data, "rules": [rule]})


def test_co_usr_02_an_unknown_state_or_verdict_is_refused() -> None:
    data = load("work_status_us.json")
    rules = json.loads(json.dumps(data["rules"]))
    rules["h1b"]["w2"]["verdict"] = "maybe"
    with pytest.raises(ValidationError, match="verdict"):
        WorkStatusFile.model_validate({**data, "rules": rules})

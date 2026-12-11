"""The shape of the two work-status rules files. The committed rules/work_status.schema.json is
built from these models; a test keeps them equal and checks both shipped files against them.
(No JSON Schema library is installed, so the models are the validator.)"""

import datetime as dt
import json
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

RuleState = Literal["in_force", "proposed", "final_not_in_force", "court_blocked", "expired"]
Verdict = Literal["allowed", "check", "not_allowed"]
Text = Field(min_length=1)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Rule(Strict):
    id: str = Text
    state: RuleState
    sets: dict[str, int]
    source: str = Text
    source_url: str = Field(pattern=r"^https://")
    checked_on: dt.date | None = Field(
        description="The day a person read the page; null = not checked"
    )
    date: dt.date | None = Field(
        default=None, description="Published or blocked; not in force only"
    )
    note: str | None = Field(default=None, description="The dated sentence shown as an info card")
    state_since: dt.date | None = Field(
        default=None, description="When the rule took its current state, when that is not `date`"
    )

    @model_validator(mode="after")
    def dated_when_not_in_force(self) -> Self:
        if self.state != "in_force" and (self.date is None or not self.note):
            raise ValueError(f"rule {self.id} is {self.state}: it needs a date and a note")
        return self


class ClockRule(Strict):
    label: str = Text
    act_from_days: int | None
    act: str | None
    source: str = Text
    warn_at: list[int] = Field(min_length=1, description="Days left that start a warning")


class TypicalSearch(Strict):
    days: int = Field(gt=0)
    as_of: str = Text
    source: str = Text
    source_url: str = Field(pattern=r"^https://")
    checked_on: dt.date


class Reporting(Strict):
    days: int = Field(gt=0)
    applies_to: list[str] = Field(min_length=1)
    label: str = Text
    act: str = Text
    source: str = Text
    source_url: str = Field(pattern=r"^https://")
    checked_on: dt.date


class VisaGraceRule(Strict):
    note: str = Text
    source: str = Text
    source_url: str = Field(pattern=r"^https://")
    warn_at: list[int] = Field(min_length=1, description="Days left that start a warning")


class CptRule(Strict):
    label: str = Text
    note: str = Text
    source: str = Text
    source_url: str = Field(pattern=r"^https://")
    warn_at: list[int] = Field(min_length=1, description="Days left that start a warning")


class StatusClocksFile(Strict):
    about: str = Field(alias="_about")
    jurisdiction: Literal["US"]
    checked: dt.date
    review_days: int = Field(gt=0)
    confirm_days: int = Field(gt=0)
    note: str = Text
    clocks: dict[str, ClockRule]
    warn_at_note: str = Text
    typical_search: TypicalSearch
    reporting: Reporting
    h1b_grace: dict[str, str]
    tn_e3_grace: VisaGraceRule
    cpt: CptRule
    unemployment: dict[str, object]
    rules_about: str = Field(alias="_rules_about")
    rules: list[Rule]


class Source(Strict):
    name: str = Text
    url: str | None = Field(pattern=r"^https://", description="None for 'other': no single page")


class Cell(Strict):
    verdict: Verdict
    reason: str = Text
    source: str = Text


class WorkStatusFile(Strict):
    about: str = Field(alias="_about")
    jurisdiction: Literal["US"]
    checked: dt.date
    sources: dict[str, Source]
    statuses: dict[str, str]
    job_types: dict[str, str]
    rules: dict[str, dict[str, Cell]]
    needs_sponsorship: list[str]
    citizenship_ok: dict[str, list[str]]

    @model_validator(mode="after")
    def every_status_has_every_job_type(self) -> Self:
        for status in self.statuses:
            if set(self.rules.get(status, {})) != set(self.job_types):
                raise ValueError(f"status {status} needs a rule for each job type")
        return self


def schema_text() -> str:
    schemas = {
        "status_clocks.json": StatusClocksFile.model_json_schema(by_alias=True),
        "work_status_us.json": WorkStatusFile.model_json_schema(by_alias=True),
    }
    return json.dumps(schemas, indent=2, sort_keys=True) + "\n"

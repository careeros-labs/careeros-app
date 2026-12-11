"""The shape of the two work-status rules files. The committed rules/work_status.schema.json is
built from these models; a test keeps them equal and checks both shipped files against them.
(No JSON Schema library is installed, so the models are the validator.)"""

import datetime as dt
import json
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

RuleState = Literal["in_force", "proposed", "final_not_in_force", "court_blocked", "expired"]
Text = Field(min_length=1)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RuleHead(Strict):
    """What every rule says, in either file: its legal state, its source and who it touches."""

    id: str = Text
    state: RuleState
    affects_status: list[str] = Field(
        min_length=1, description="Work statuses this rule touches; a state change asks them again"
    )
    source: str = Text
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


class Rule(RuleHead):
    sets: dict[str, int]
    source_url: str = Field(pattern=r"^https://")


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


Answer = Literal["allowed", "conditional", "blocked"]


class WorkRule(RuleHead):
    """A rule about what a status may do. Only an in_force rule is read by matching."""

    source_url: str | None = Field(
        pattern=r"^https://", description="null only where no single page covers the status"
    )


class WorkTypeCell(Strict):
    answer: Answer
    reason: str = Text
    rule: str = Field(min_length=1, description="The in_force rule this answer comes from")


class StatusEntry(Strict):
    code: str = Text
    label: str = Text
    work_types: dict[str, WorkTypeCell]
    conditions: list[str] = Field(description="Condition codes behind a conditional answer")
    needs_sponsorship: bool
    clocks: list[str] = Field(description="Ids in status_clocks.json `clocks`")
    duties: list[str] = Field(description="Sections of status_clocks.json: h1b_grace, reporting")


class WorkStatusFile(Strict):
    about: str = Field(alias="_about")
    schema_version: Literal["1.0"]
    jurisdiction: Literal["US"]
    checked: dt.date
    job_types: dict[str, str]
    statuses: list[StatusEntry]
    citizenship_ok: dict[str, list[str]]
    rules: list[WorkRule]

    @model_validator(mode="after")
    def cells_follow_rules_in_force(self) -> Self:
        by_id = {r.id: r for r in self.rules}
        if len(by_id) != len(self.rules):
            raise ValueError("a rule id is used twice")
        for status in self.statuses:
            if set(status.work_types) != set(self.job_types):
                raise ValueError(f"status {status.code} needs an answer for each job type")
            for kind, cell in status.work_types.items():
                rule = by_id.get(cell.rule)
                if rule is None:
                    raise ValueError(f"{status.code}/{kind}: no rule {cell.rule}")
                if rule.state != "in_force" or status.code not in rule.affects_status:
                    raise ValueError(
                        f"{status.code}/{kind}: rule {cell.rule} is not in force for it"
                    )
        return self


def schema_text() -> str:
    schemas = {
        "status_clocks.json": StatusClocksFile.model_json_schema(by_alias=True),
        "work_status_us.json": WorkStatusFile.model_json_schema(by_alias=True),
    }
    return json.dumps(schemas, indent=2, sort_keys=True) + "\n"

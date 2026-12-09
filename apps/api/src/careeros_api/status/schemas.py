from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

StatusKind = Literal["ead_end", "opt_end", "stem_opt_end"]


class StatusDateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ends_on: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    consent: bool = Field(
        description="Must be true: an immigration date is stored only with the person's OK"
    )


class StatusClock(BaseModel):
    id: UUID
    kind: StatusKind
    label: str
    ends_on: date
    days_left: int = Field(description="Days from today (UTC) to the end date; below 0 = passed")
    act: str | None = Field(description="What the person can do now, when a rule says so")
    source: str
    needs_confirm: bool = Field(description="Not confirmed for 90 days: ask the person again")
    confirmed_at: datetime
    version: int


class StatusOut(BaseModel):
    """Worked out on read from the person's own dates; nothing here is stored."""

    clocks: list[StatusClock] = Field(description="Soonest end first")
    checked: date = Field(description="When the rules behind these clocks were last checked")
    rules_may_have_changed: bool = Field(description="The rules were checked over 90 days ago")
    note: str

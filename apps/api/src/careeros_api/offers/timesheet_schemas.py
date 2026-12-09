from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

TimesheetStatus = Literal["draft", "submitted", "approved", "waiting_too_long"]
Hours = Annotated[Decimal, Field(ge=0, le=168, decimal_places=2)]


class TimesheetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_id: UUID
    week_start: date = Field(description="The Monday of the week")
    hours: Hours
    submitted_on: date | None = None


class TimesheetPatch(BaseModel):
    """Send only what changes; null clears submitted_on or approved_on."""

    model_config = ConfigDict(extra="forbid")
    hours: Hours | None = None
    submitted_on: date | None = None
    approved_on: date | None = None


class TimesheetOut(BaseModel):
    id: UUID
    contract_id: UUID
    week_start: date
    hours: Decimal
    submitted_on: date | None
    approved_on: date | None
    status: TimesheetStatus = Field(
        description="waiting_too_long: submitted, not approved after 3 working days (Mon-Fri)"
    )
    working_days_waiting: int = Field(description="Since submitting, while not approved; else 0")
    created_at: datetime
    version: int = Field(description="Send it back as If-Match; it grows by 1 per change")


class TimesheetListOut(BaseModel):
    items: list[TimesheetOut] = Field(description="Newest week first, at most 260 (5 years)")

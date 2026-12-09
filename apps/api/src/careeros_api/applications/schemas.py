from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

# The job's workplace values; jobs imports this module, so it cannot import them back.
JobWorkplace = Literal["remote", "hybrid", "onsite"]
ApplicationStage = Literal[
    "saved",
    "applied",
    "submitted_by_vendor",
    "screening",
    "assessment",
    "interview",
    "offer",
    "negotiating",
    "accepted",
    "rejected",
    "withdrawn",
    "ghosted",
]


class ApplicationCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID


class ApplicationUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: ApplicationStage


class ApplicationJobOut(BaseModel):
    id: UUID
    title: str
    company_name: str | None
    workplace: JobWorkplace | None


class ApplicationOut(BaseModel):
    id: UUID
    stage: ApplicationStage
    stage_changed_at: datetime
    applied_at: datetime | None
    created_at: datetime
    version: int
    job: ApplicationJobOut


class ApplicationListOut(BaseModel):
    items: list[ApplicationOut]
    next_cursor: str | None


class MyApplication(BaseModel):
    """What a job card shows when the user already saved or applied to the job."""

    id: UUID
    stage: ApplicationStage


# Ported from careeros careeros/applications/events.py (KINDS: follow_up_sent, recruiter_response).
# What a person may add by hand; stage changes go through PATCH, rounds through their own routes.
AddedEventType = Literal["note", "follow_up_sent", "reply_received", "follow_up_snoozed"]
EventType = Literal[
    "stage_changed", "round_added", "note", "follow_up_sent", "reply_received", "follow_up_snoozed"
]
SNOOZE_MAX_DAYS = 60


class EventIn(BaseModel):
    """A note, a follow-up you sent, a reply you got, or "remind me on" a later day."""

    model_config = ConfigDict(extra="forbid")
    type: AddedEventType
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    remind_on: date | None = None

    @model_validator(mode="after")
    def fits_its_type(self) -> Self:
        if self.type == "note" and not self.note:
            raise ValueError("a note needs text")
        if (self.type == "follow_up_snoozed") != (self.remind_on is not None):
            raise ValueError("remind_on is needed for a snooze and only for a snooze")
        today = datetime.now(UTC).date()
        if self.remind_on and not today < self.remind_on <= today + timedelta(SNOOZE_MAX_DAYS):
            raise ValueError(f"remind_on must be within the next {SNOOZE_MAX_DAYS} days")
        return self


class TimelineEventOut(BaseModel):
    id: UUID
    type: EventType
    at: datetime
    actor: str
    from_stage: ApplicationStage | None
    to_stage: ApplicationStage | None
    note: str | None
    remind_on: date | None
    round_id: UUID | None


class TimelineOut(BaseModel):
    items: list[TimelineEventOut]

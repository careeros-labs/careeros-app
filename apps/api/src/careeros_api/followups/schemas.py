from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.applications import ApplicationJobOut, ApplicationStage

# maybe_ghosted is only a suggestion: the person confirms it by moving the stage to ghosted.
FollowUpReason = Literal["follow_up", "maybe_ghosted"]


class FollowUpWaits(BaseModel):
    """Days of silence before a follow-up is due, and before "maybe ghosted" is suggested."""

    model_config = ConfigDict(extra="forbid")
    follow_up_days: Annotated[int, Field(ge=1, le=60)] = 7
    ghost_days: Annotated[int, Field(ge=7, le=90)] = 21


class FollowUpOut(BaseModel):
    application_id: UUID
    stage: ApplicationStage
    job: ApplicationJobOut
    reason: FollowUpReason
    due_on: date
    last_activity_at: datetime


class FollowUpListOut(BaseModel):
    items: list[FollowUpOut]

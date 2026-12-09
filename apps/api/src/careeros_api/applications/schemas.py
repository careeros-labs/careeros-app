from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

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

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class SourceHealth(BaseModel):
    id: UUID
    company: str
    reader: str = Field(description="greenhouse, lever, ashby, workday, ...")
    url: str
    tier: Literal["hot", "normal", "cold"]
    status: Literal["ok", "failing", "paused"]
    last_read_at: datetime | None = Field(description="Last good read")
    last_checked_at: datetime | None = Field(description="Last read, good or bad")
    next_read_at: datetime | None = Field(description="null while paused")
    jobs: int = Field(description="Active public jobs on this board")
    jobs_today: int = Field(description="Of those, first seen in the last 24 hours")
    last_error: str | None = Field(description="Why the last read failed, in plain words")
    fail_count: int = Field(description="Failed reads in a row; paused after 6")


Tier = Literal["hot", "normal", "cold"]


class SourcesSummary(BaseModel):
    """How far reading the public job boards has got. Counts only: no board, company or job."""

    boards: int = Field(description="Job boards we read (paused ones left out)")
    read: int = Field(description="Of those, read at least once, well or not")
    waiting: int = Field(description="Of those, never read yet")
    failing: int = Field(description="Of those, whose last read failed")
    last_read_at: datetime | None = Field(description="The newest good read of any board")
    collecting: bool = Field(
        description="True while some board was never read: an empty search may fill up soon"
    )


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=500, description="The board's public link")
    company: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    tier: Tier = Field("normal", description="How often: hot 15 min, normal 8 h, cold 7 days")


class SourceUpdateIn(BaseModel):
    """Leave a field out to keep it. Resuming (active) wakes the board now."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["active", "paused"] | None = None
    tier: Tier | None = None


class SystemHealth(BaseModel):
    worker_seen_at: datetime | None = Field(description="Last sign of life from a worker")
    scheduler_seen_at: datetime | None = Field(description="Last scheduler run")
    tasks_waiting: int = Field(description="Tasks due and not yet picked up")
    tasks_failed: int = Field(description="Tasks that gave up after their last try")
    oldest_waiting_at: datetime | None = Field(description="Due time of the oldest waiting task")


class SourceSuggestion(BaseModel):
    """A board we do not read yet that job links point at. Nothing was fetched to find it."""

    url: str = Field(description="The board's link, ready for addSource")
    reader: str
    company_guess: str = Field(description="From the link; check it before adding")
    jobs: int = Field(
        description="Public jobs linking here, plus saves when 10+ people saved (give or take 2)"
    )
    public_jobs: int = Field(description="Public jobs whose link points at this board (1 or more)")
    example_title: str | None = Field(description="A public job's title; never a private one")
    example_url: str | None = Field(description="That public job's link")


class DismissIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=500)

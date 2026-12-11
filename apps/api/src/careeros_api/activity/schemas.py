from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ActivityKind = Literal["stage_moved", "run_prepared", "run_skipped"]
ActivityUndo = Literal["undo_move", "cannot_undo", "none"]


class ActivityItemOut(BaseModel):
    kind: ActivityKind = Field(
        description="stage_moved: a mail moved an application; run_prepared: Autopilot got a job "
        "ready for you; run_skipped: Autopilot skipped a job for a safety reason"
    )
    at: datetime
    text: str = Field(description="What happened, in plain words")
    job_id: UUID
    job_title: str
    company_name: str | None
    application_id: UUID | None = Field(description="Only for stage_moved")
    event_id: UUID | None = Field(description="Only for stage_moved: the move, for undoMailMove")
    from_stage: str | None = Field(description="Only for stage_moved: the stage it moved from")
    proof: str = Field(description="An app link to what caused it: the mail, or Autopilot")
    undo: ActivityUndo = Field(
        description="undo_move: undo it with undoMailMove(event_id); cannot_undo: older than 30 "
        "days, moved again since, or a safety skip; none: nothing to "
        "undo (a prepared job is only a suggestion)"
    )


class ActivityFeedOut(BaseModel):
    items: list[ActivityItemOut] = Field(description="Newest first")

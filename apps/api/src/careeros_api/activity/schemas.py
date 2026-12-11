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
    decision_id: UUID | None = Field(
        default=None,
        description="Why CareerOS decided this, for getDecisionWhy; null when no reason was kept",
    )


class ActivityFeedOut(BaseModel):
    items: list[ActivityItemOut] = Field(description="Newest first")


class DecisionOut(BaseModel):
    id: UUID
    kind: Literal["ranking", "fit", "ghost_flag", "recommendation"]
    subject_type: Literal["autopilot_run"]
    subject_id: UUID = Field(description="What was decided: the Autopilot run")
    rules_version: str = Field(description="The version of the rules that decided")
    text: str = Field(description="Why, in plain words built by code (never by a model)")
    reasons: list[str] = Field(
        description="One line per fit reason, each saying matches, does not match or check this"
    )
    at: datetime

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.jobs.schemas import FitOut

# Careful only at launch: nothing leaves CareerOS without the user's click.
AutopilotMode = Literal["off", "careful"]
MinFit = Literal["good", "excellent"]
AllowedTaxTerm = Literal["w2", "c2c", "1099"]
RunState = Literal["queued", "needs_you", "ready_for_you", "submitted", "failed", "skipped"]
StopCode = Literal["off", "paused", "interview_soon", "no_profile"]


class AutopilotSettingsIn(BaseModel):
    """The defaults here are the only copy: a person without saved settings gets these."""

    model_config = ConfigDict(extra="forbid")
    mode: AutopilotMode = "off"
    daily_cap: int = Field(default=5, ge=1, le=20, description="New runs in any 24 hours")
    company_cap: int = Field(
        default=2, ge=1, le=20, description="New runs at one company in 24 hours"
    )
    max_age_days: int = Field(default=14, ge=1, le=60, description="Only jobs posted this recently")
    min_fit: MinFit = "good"
    tax_terms: list[AllowedTaxTerm] = Field(
        default=[], max_length=3, description="Empty: any. Else the job must state one of these"
    )
    pause_until: date | None = Field(
        default=None, description="Nothing new is prepared up to this day"
    )


class AutopilotSettingsOut(AutopilotSettingsIn):
    # Every field is always sent, so the contract marks them required.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
    paused: bool = Field(description="pause_until is today or later (UTC)")
    still_looking_due: bool = Field(
        default=False,
        description="14 days with no card share and no 'still looking' answer: nothing new is"
        " prepared until the person answers on their submit card",
    )


class PauseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    until: date | None = Field(description="null ends the pause")


class RunJobOut(BaseModel):
    id: UUID
    title: str
    company_name: str | None
    apply_url: str | None


class RunOut(BaseModel):
    id: UUID
    state: RunState
    reason: str = Field(description="Why it is in this state, in plain words")
    job: RunJobOut
    undoable: bool = Field(description="Skipped by you: undoAutopilotSkip puts it back")
    version: int
    created_at: datetime
    updated_at: datetime


class RunCounts(BaseModel):
    queued: int
    needs_you: int
    ready_for_you: int
    submitted: int
    failed: int
    skipped: int


class RunListOut(BaseModel):
    items: list[RunOut]
    counts: RunCounts = Field(description="Every run of the person, by state")
    next_cursor: str | None


class PrepareOut(BaseModel):
    items: list[RunOut] = Field(description="The runs this request made (or made before)")
    stopped: StopCode | None = Field(description="Why nothing new was prepared, if so")
    message: str
    still_looking_due: bool = Field(
        default=False, description="Stopped as paused until 'still looking?' is answered"
    )
    legal_reconfirm_due: bool = Field(
        default=False,
        description="Stopped as paused until the person confirms their legal answers are still"
        " true (CO-ANS-09, confirmLegalCore)",
    )


class RunUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["submitted", "skipped"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class ReviewResumeOut(BaseModel):
    kind: Literal["pinned_version", "newest_upload"]
    id: UUID = Field(description="The tailored version's document id, or the upload's resume id")
    name: str = Field(description="The company it is pinned for, or the upload's file name")


class ReviewAnswerOut(BaseModel):
    key: str
    label: str = Field(description="The question as forms usually ask it")
    answer: str | None
    source: Literal["profile", "needs_you"] = Field(
        description="profile: your saved answer. needs_you: not saved, or waiting for your"
        " 'still true?'; you answer it on the form. Never an AI answer."
    )
    legal: bool = Field(description="Work status or sponsorship: only ever typed by you")
    needs_reconfirm: bool = Field(
        description="A saved legal answer waiting for your 'still true' (confirmLegalCore)"
    )


class RunReviewOut(BaseModel):
    run: RunOut
    resume: ReviewResumeOut | None = Field(description="null: no resume uploaded yet")
    answers: list[ReviewAnswerOut]
    if_ignored: str = Field(description="What happens if you do nothing")


# CO-APP-06: what a batch does to each chosen job. prepare and needs_you make a run (never a
# submit); skip makes none, or a safety-skipped run; wait: the daily cap, another day.
BatchWill = Literal["prepare", "needs_you", "skip", "wait"]
BATCH_CAP = 10


class SelectedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_ids: list[UUID] = Field(min_length=1, max_length=BATCH_CAP)


class PrepareSelectedIn(SelectedIn):
    typed_count: int = Field(ge=0, description="The count the person typed to confirm")


class SelectedItemOut(BaseModel):
    job: RunJobOut
    will: BatchWill
    reason: str


class SelectedPreviewOut(BaseModel):
    items: list[SelectedItemOut]
    to_type: int = Field(description="How many will be prepared: the number the person types")
    stopped: StopCode | None = Field(description="Why nothing will be prepared, if so")
    message: str
    still_looking_due: bool = Field(
        default=False, description="Stopped until 'still looking?' is answered, as in Prepare"
    )
    legal_reconfirm_due: bool = Field(
        default=False, description="Stopped until the legal answers are confirmed, as in Prepare"
    )


class PlanItemOut(SelectedItemOut):
    fit: FitOut | None = Field(description="Why this job: its fit, with the reasons")


class PreparePlanOut(BaseModel):
    """CO-UX-14: what Prepare would do now; nothing is made. Items: picked first (best fit
    first), then the ones skipped for your safety, then the ones a cap holds for another day."""

    items: list[PlanItemOut]
    stopped: StopCode | None = Field(description="Why nothing would be prepared, if so")
    message: str = Field(description="The plan in one line")
    left_today: int = Field(description="Jobs the daily cap still allows today")
    daily_cap: int
    company_cap: int
    not_matching: int = Field(
        description="Recent jobs left out: under your fit minimum, too old, or on a tax term you"
        " do not take"
    )
    takes: str = Field(description="How long Prepare takes, in words")
    still_looking_due: bool = Field(default=False, description="As in Prepare")
    legal_reconfirm_due: bool = Field(default=False, description="As in Prepare")


class BatchProgressOut(BaseModel):
    """CO-UX-14: the true state of one prepared batch (its Idempotency-Key). Undo batch cancels
    what still waits."""

    prepared_at: datetime
    total: int
    waiting: int = Field(description="Ready for you or needing you: not sent, not skipped")
    submitted: int
    skipped: int
    failed: int
    text: str

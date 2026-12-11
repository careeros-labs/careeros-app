from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Careful only at launch: nothing leaves CareerOS without the user's click.
AutopilotMode = Literal["off", "careful"]
MinFit = Literal["good", "excellent"]
AllowedTaxTerm = Literal["w2", "c2c", "1099"]
RunState = Literal["queued", "needs_you", "ready_for_you", "submitted", "failed", "skipped"]
StopCode = Literal["off", "paused", "interview_soon", "no_profile"]
# Why Prepare put a run where it did; "unknown" for runs from before codes were kept.
ReasonCode = Literal[
    "ready", "no_apply_link", "legal_question", "possible_scam", "hidden_company", "unknown"
]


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
    review_direct: bool = Field(
        default=True, description="Apply runs for jobs you found: start only on 'start now'"
    )
    review_vendor_submitted: bool = Field(
        default=True, description="Apply runs for jobs a vendor sent: start only on 'start now'"
    )
    review_auto_prepared: bool = Field(
        default=True,
        description="Apply runs for jobs autopilot prepared: start only on 'start now'",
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


class ApplyMetricsRow(BaseModel):
    day: date = Field(description="By the day it was prepared (UTC), not the day you applied")
    source: str = Field(description="Where the job came from: the ATS or board, e.g. lever")
    prepared: int
    submitted: int = Field(description="Marked submitted by you")
    confirmed: int = Field(
        description="Submitted, with a confirmation mail or a confirmation you pasted"
    )
    confirmed_text: str = Field(description='e.g. "2 of 3 confirmed"')
    confirmation_rate: float | None = Field(description="confirmed / submitted, from 10 submitted")
    needs_you: dict[ReasonCode, int] = Field(description="Runs that needed you, by reason")
    skipped_for_safety: dict[ReasonCode, int]
    unknown_reason: int = Field(description="Runs from before reasons were kept")


class AutopilotEffortOut(BaseModel):
    """NFR-12: the person's own active minutes in CareerOS, on their own days."""

    today_minutes: int
    week_minutes: int = Field(description="Today and the 6 days before it")
    long_days: int = Field(description="Days of the last 7 with more than 20 minutes")
    suggest_fewer: bool = Field(description="5 or more long days: suggest fewer lanes and cards")
    goal_minutes: int


class ApplyMetricsOut(BaseModel):
    days: int
    rows: list[ApplyMetricsRow] = Field(description="Newest day first, then by source")
    auto_submits: str
    not_counted: list[str] = Field(description="What these numbers do not include yet")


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


class AutopilotTaskEvidenceOut(BaseModel):
    task: Literal["apply"]
    submitted: int = Field(description="Runs you marked submitted")
    clean: int = Field(
        description="Submitted, no skip of it undone, and none of its review answers saved"
        " between prepare and submit"
    )
    edited: int = Field(description="Submitted after you saved one of its review answers")
    undone: int = Field(description="Runs whose skip you undid")
    clean_in_a_row: int = Field(description="Clean runs since the last edit or undo")
    needed: int = Field(description="Clean runs in a row a promotion would need (CO-AUTO-03)")
    text: str = Field(description='e.g. "12 of 30 clean in a row · 1 edited · 0 undone"')
    would_drop: str | None = Field(
        description="Why the task would drop a level (CO-AUTO-04); shown only, never applied"
    )


class AutopilotEvidenceOut(BaseModel):
    tasks: list[AutopilotTaskEvidenceOut]
    note: str


class AutonomyLevelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = Field(
        ge=0, le=4, description="0 suggest, 1 prepare, 2 undo window, 3 tell, 4 silent"
    )


class AutonomyLevelOut(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)
    task: str
    label: str
    level: int
    default: int
    ceiling: int = Field(description="The highest level this task may ever have; fixed in code")
    allowed: int = Field(
        description="The highest level the person may pick today; higher needs clean runs + a tap"
    )
    dropped_at: datetime | None = Field(
        default=None, description="When this task last dropped a level by itself (CO-AUTO-04)"
    )
    dropped_reason: str | None = Field(
        default=None, description="One line on why; cleared when the person sets a level"
    )


class AutonomyLevelsOut(BaseModel):
    tasks: list[AutonomyLevelOut]


class SwitchOut(BaseModel):
    scope: Literal["global", "ats", "user"]
    key: str = Field(description="global, the ATS (e.g. greenhouse), or the person's id")
    paused: bool = Field(description="true: nothing is submitted in this scope")
    reason: str
    tripped_at: datetime = Field(description="When the switch last changed")
    automatic: bool = Field(description="true: tripped by the rate check; false: by a person")


class TeamSwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["global", "ats"]
    key: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,60}$")] = Field(
        description='"global" for the global switch, else the ATS, e.g. greenhouse'
    )
    paused: bool
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class MySwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: bool

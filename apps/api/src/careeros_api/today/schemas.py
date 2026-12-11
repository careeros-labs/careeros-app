from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from careeros_api.applications import ApplicationStage
from careeros_api.interviews.schemas import InterviewOut, QuestionReview, RoundNudge
from careeros_api.jobs.schemas import JobCard
from careeros_api.profile.schemas import LegalReconfirmOut


class TodayApplication(BaseModel):
    id: UUID = Field(description="The application")
    job_id: UUID
    job_title: str
    company_name: str | None
    stage: ApplicationStage
    waiting_since: datetime = Field(
        description="Last sign of life: the stage change, or for a follow-up the latest timeline "
        "row or interview round"
    )
    days_waiting: int = Field(description="Whole days since then")
    next_step: str = Field(description="One suggested next step, in plain words")


class TodayCounts(BaseModel):
    """How many items each list has before its cap. new_matches counts among the up to 200 newest
    candidates scored per request, and interviews_soon among the next 50 rounds."""

    follow_ups_due: int
    new_matches: int
    saved_not_applied: int
    interviews_soon: int
    maybe_ghosted: int = Field(
        description="Applications the follow-ups rule calls maybe ghosted (GET /follow-ups, "
        "reason maybe_ghosted); they are not in follow_ups_due"
    )
    debriefs_due: int = 0
    reviews_due: int = 0


class TodayDifferentSlot(BaseModel):
    """One new job that is not a strong fit, so CareerOS can learn whether a job's place in the
    list changes what you do with it. Always shown marked 'something different' (CO-EVAL-04)."""

    job: JobCard
    position: int = Field(ge=1, description="Where to put it among new_matches (1 = top)")


class TodayOut(BaseModel):
    follow_ups_due: list[TodayApplication] = Field(
        description="The follow-ups due that GET /follow-ups lists with reason follow_up (one "
        "rule for both); oldest first; at most 7"
    )
    new_matches: list[JobCard] = Field(
        description="Open jobs first seen in the last 24 hours with an excellent or good fit, not "
        "saved yet; best first; at most 5. Empty until the person has a profile"
    )
    saved_not_applied: list[TodayApplication] = Field(
        description="Saved 3 or more days ago and still saved; oldest first; at most 7"
    )
    interviews_soon: list[InterviewOut] = Field(
        description="Interview rounds not ended yet that start within 7 days; soonest first; at "
        "most 7"
    )
    debriefs_due: list[InterviewOut] = Field(
        default=[],
        description="Rounds that ended 2 hours to 7 days ago with no questions written down: "
        "ask 'which questions did they ask?'; latest first; at most 7",
    )
    reviews_due: list[QuestionReview] = Field(
        default=[],
        description="Questions that felt weak, back for review 1, 3, 7 and 14 days after their "
        "round; oldest due first; at most 7. Mark one done with markQuestionReviewed",
    )
    round_nudges: list[RoundNudge] = Field(
        default=[],
        description="Thank-you and follow-up notes to send after a round (CO-INT-08); oldest first;"
        " at most 7. The drafts are at getAfterRoundDrafts; you send them yourself",
    )
    legal_reconfirm: LegalReconfirmOut | None = Field(
        default=None,
        description="Legal answers or the work status not confirmed for 90 days (or since a new"
        " work status): no filler uses them until the person taps 'still true'"
        " (confirmLegalCore). null when all are fresh (CO-ANS-09)",
    )
    counts: TodayCounts

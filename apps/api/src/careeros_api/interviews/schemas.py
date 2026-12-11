from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from careeros_api.applications import ApplicationJobOut
from careeros_api.platform.clock import TimeZone

# Contract roles usually go vendor screen → prime vendor screen → client rounds → HR → offer.
RoundType = Literal[
    "vendor_screen",
    "prime_screen",
    "client_technical",
    "client_coding",
    "client_manager",
    "client_panel",
    "hr_final",
    "other",
]
RoundFormat = Literal["phone", "video", "onsite"]
# pending until it happens; a result only after the round has started (checked in the service).
RoundOutcome = Literal["pending", "passed", "failed"]


Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
# Meeting links are checked in the service (public http(s) only), like contact links.
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
# What to have ready on the day; "no_ai": the person uses no AI help during the interview.
ChecklistItem = Literal["id_ready", "camera_on", "quiet_room", "no_ai"]


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value


class DebriefPromise(_Form):
    """Something the person said they would do, e.g. send a code sample by Friday."""

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    due_on: date | None = None
    done: bool = False


# A weak question comes back for review this many days after the round (the old app's rule).
REVIEW_DAYS = (1, 3, 7, 14)
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class QuestionMark(_Form):
    """One line of `questions`: whether the answer felt weak, and the skill it tested."""

    question: Question
    skill: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    weak: bool = False
    reviews: Annotated[int, Field(ge=0, le=len(REVIEW_DAYS))] = Field(
        default=0, description="Reviews done so far; changed by markQuestionReviewed"
    )


class Debrief(_Form):
    """Written after the round: what went well, the questions asked (one per line), one topic
    for the thank-you note, and the promises made."""

    went_well: Notes | None = None
    questions: Notes | None = None
    topic: Name | None = None
    promises: Annotated[list[DebriefPromise], Field(max_length=20)] = []
    interviewer: Name | None = Field(
        default=None, description="Who interviewed you and how to reach them, in your words"
    )
    marks: Annotated[list[QuestionMark], Field(max_length=100)] = Field(
        default=[],
        description="Per question line: felt weak and skill; a mark without its line is dropped",
    )
    reply_by: date | None = Field(
        default=None, description="The day the recruiter said you would hear back"
    )
    thank_you_sent: bool = Field(
        default=False, description="You sent the thank-you note yourself; CareerOS sends nothing"
    )
    follow_ups_sent: Annotated[list[date], Field(max_length=2)] = Field(
        default=[], description="The days you sent a follow-up yourself; at most two"
    )

    @model_validator(mode="after")
    def marks_follow_the_lines(self) -> Debrief:
        lines = {line.strip() for line in (self.questions or "").splitlines()}
        kept: dict[str, QuestionMark] = {}
        for mark in self.marks:
            if mark.question in lines:
                kept.setdefault(mark.question, mark)
        self.marks = list(kept.values())
        return self


class RoundIn(_Form):
    """Times need their offset ("2027-03-16T10:00:00-05:00" or "…Z"): a time without one is
    refused, because nobody could tell whose 10 am it is."""

    round_type: RoundType
    format: RoundFormat | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None
    other_tz: TimeZone
    outcome: RoundOutcome = "pending"
    with_whom: Name | None = None
    location: Name | None = None
    meeting_link: Link | None = None
    notes: Notes | None = None


class RoundUpdateIn(_Form):
    """Only the fields sent change; null clears an optional field. round_type, starts_at,
    other_tz and outcome cannot be null."""

    round_type: RoundType | None = None
    format: RoundFormat | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    other_tz: TimeZone | None = None
    outcome: RoundOutcome | None = None
    with_whom: Name | None = None
    location: Name | None = None
    meeting_link: Link | None = None
    notes: Notes | None = None
    # A debrief only once the round has started (checked in the service); null removes it.
    debrief: Debrief | None = None
    # The ticked items; null unticks all.
    checklist: list[ChecklistItem] | None = None


REQUIRED = ("round_type", "starts_at", "other_tz", "outcome")
# Personal data about the round: stored only sealed (see the migration).
PRIVATE = ("with_whom", "location", "meeting_link", "notes", "debrief", "checklist")


class RoundClashOut(BaseModel):
    """Another round of the same person whose time overlaps this one (any application)."""

    id: UUID
    application_id: UUID
    round_type: RoundType
    starts_at: datetime
    ends_at: datetime | None
    job: ApplicationJobOut


class RoundOut(BaseModel):
    id: UUID
    application_id: UUID
    round_type: RoundType
    format: RoundFormat | None
    starts_at: datetime
    ends_at: datetime | None
    other_tz: str
    outcome: RoundOutcome
    with_whom: str | None
    location: str | None
    meeting_link: str | None
    notes: str | None
    # Rounds saved before debriefs and checklists existed have neither.
    debrief: Debrief | None = None
    checklist: list[ChecklistItem] = []
    # A warning only: an overlapping round is still saved.
    clashes: list[RoundClashOut] = []
    # Also a warning: other rounds that start or end less than 30 minutes from this one.
    too_close: list[RoundClashOut] = []
    created_at: datetime
    updated_at: datetime
    version: int


class RoundListOut(BaseModel):
    items: list[RoundOut]


class InterviewOut(RoundOut):
    """A round with the job it is for, for lists across applications."""

    job: ApplicationJobOut


class InterviewListOut(BaseModel):
    items: list[InterviewOut]


class PrepStep(BaseModel):
    minutes: int
    step: str
    detail: str


SayFor = Literal["short", "medium", "long"]


class PrepSkill(BaseModel):
    skill: str
    level: Literal["proven", "mentioned", "none"]


class PrepStory(BaseModel):
    case_study_id: UUID
    title: str
    skills: list[str] = Field(description="The job's skills its confirmed stories show")


class AskedBefore(BaseModel):
    """CO-INT-05: one question from the person's own debrief of an earlier round there."""

    question: str
    asked_at: datetime = Field(
        description="When that round started; show its day in the person's zone"
    )
    round_type: RoundType
    job_title: str
    skill: str | None = None
    felt_weak: bool = False


NudgeKind = Literal["thank_you", "follow_up"]


class RoundNudge(BaseModel):
    """CO-INT-08: a thank-you or follow-up note the person should send after a round."""

    round_id: UUID
    kind: NudgeKind
    due_on: date
    job: ApplicationJobOut


class RoundDraft(BaseModel):
    subject: str
    body: str = Field(description="A draft to edit and send yourself; it holds only your own facts")
    due_on: date


class AfterRoundOut(BaseModel):
    thank_you: RoundDraft | None = None
    follow_up: RoundDraft | None = None


class QuestionReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    step: Annotated[int, Field(ge=0, lt=len(REVIEW_DAYS))] = Field(
        description="The review being marked done: the `step` Today showed"
    )


class QuestionReview(BaseModel):
    """A question that felt weak, due for review again."""

    round_id: UUID
    question: str
    skill: str | None
    step: int = Field(description="Reviews done so far, 0 to 3")
    due_on: date
    job: ApplicationJobOut


class PrepStar(BaseModel):
    """CO-INT-06: one skill the job names, with the confirmed story that shows it. The words are
    the person's own; with no confirmed story `gap` is true and nothing is written for them."""

    skill: str
    gap: bool
    evidence_id: UUID | None = Field(description="The confirmed story it comes from")
    situation: str | None = None
    action: str | None = None
    result: str | None = None
    missing: str | None = Field(default=None, description="What to do about a gap, in plain words")


class CardRate(BaseModel):
    tax_term: Literal["c2c", "w2", "1099"]
    text: str = Field(description="Your lowest rate for this term, e.g. 85.00 USD per hour")


class VendorScreenCard(BaseModel):
    """CO-INT-09: your own saved facts, to have open for a vendor or prime screen."""

    rates: list[CardRate]
    work_status: str | None = Field(description="Only as you stored it, with your OK")
    start_date: str | None
    location: str | None
    rtr: Literal["active", "none"] = Field(
        description="Whether a vendor holds your right to represent for this job"
    )
    rtr_vendor: str | None
    rtr_expires_on: date | None
    missing: list[str] = Field(description="Facts you have not saved yet; never guessed")


class InterviewQuestion(BaseModel):
    """CO-INT-01: a likely question and where it comes from. Never invented by CareerOS."""

    text: str
    reason: str = Field(description="Plain words on where the question comes from")
    source: Literal["posting", "your_log"]


class TaskCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]


class TaskCheckSignal(BaseModel):
    code: str
    text: str = Field(description="Why it matters, in plain words")
    quote: str = Field(description="The task's own words")


class TaskCheckOut(BaseModel):
    """CO-INT-10: a warning only; it never blocks. Nothing from the pasted text is stored."""

    verdict: Literal["fine", "check", "careful"]
    line: str
    signals: list[TaskCheckSignal]


class PrepOut(BaseModel):
    """A prep plan sized to the time the person has. While the round is on, `hidden` is true and
    the plan is empty: CareerOS gives no help during a real interview."""

    minutes: int
    hidden: bool
    steps: list[PrepStep]
    ask_them: list[str]
    skills: list[PrepSkill] = Field(
        default=[], description="Your skills the job names, the unproven ones first"
    )
    stories: list[PrepStory] = Field(default=[], description="Case studies to say out loud")
    say_for: SayFor = Field(
        default="long",
        description="Which spoken case-study version fits the time: 30 seconds, 1 or 2 minutes",
    )
    notes: list[str] = Field(
        default=[],
        description="The round's notes, then your notes on this application, newest first",
    )
    asked_before: list[AskedBefore] = Field(
        default=[],
        description="Questions asked at this company before, from your own debriefs, newest first",
    )
    star: list[PrepStar] = Field(
        default=[],
        description="Per skill the job names: the confirmed story in STAR parts, or a gap",
    )
    vendor_card: VendorScreenCard | None = Field(
        default=None, description="Only for a vendor screen or prime screen round"
    )
    likely_questions: list[InterviewQuestion] = Field(
        default=[],
        description="At most 8: up to 5 from the skills the posting names, then questions from"
        " your own debriefs at this company",
    )

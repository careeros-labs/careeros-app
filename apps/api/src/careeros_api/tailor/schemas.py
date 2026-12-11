from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.evidence.schemas import ProofLevel

# Honest rewrites lines to show how each skill was used; Strong also reorders and rewrites more.
# Neither may add anything the person's evidence does not prove.
Strength = Literal["honest", "strong"]
TaskState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
ChangeStatus = Literal["proposed", "accepted", "rejected"]


class TailorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_id: UUID
    profile_id: UUID | None = None  # the default profile when missing
    strength: Strength = "honest"


class CoverLetterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resume_id: UUID
    profile_id: UUID | None = None


class TaskError(BaseModel):
    code: str
    message: str


class TaskOut(BaseModel):
    id: UUID
    kind: Literal["tailor", "cover_letter"]
    state: TaskState
    progress: Annotated[int, Field(ge=0, le=100)]
    step: str | None  # plain words: "Checking every line against your evidence"
    result: str | None  # the document's address once it is ready
    error: TaskError | None
    created_at: datetime
    updated_at: datetime


class TaskStarted(BaseModel):
    task_id: UUID
    state: TaskState


class ProofOut(BaseModel):
    """A line of the person's own resume that proves the change."""

    resume_id: UUID
    line_n: int
    text: str


class ChangeOut(BaseModel):
    id: UUID
    # The line this change replaces or removes; for an added line (before is null), the line it
    # goes after, 0 meaning the top.
    line_n: int
    before: str | None
    after: str | None  # null when the change removes the line
    reason: str  # "Shows the Airflow use the job asks for"
    proof: list[ProofOut]
    status: ChangeStatus


class DocumentLine(BaseModel):
    n: int
    text: str
    # A cover letter sentence: the resume lines it is based on (empty for a sentence about the
    # job). Always empty on a tailored resume, whose proof is on each change.
    proof: list[ProofOut]


class DocumentOut(BaseModel):
    id: UUID
    kind: Literal["resume", "cover_letter"]
    job_id: UUID
    resume_id: UUID
    status: Literal["draft", "approved", "sent"]
    version: int
    fact_check: Literal["passed", "failed"]  # every line traced to evidence, or not
    # Proposed changes the fact check threw away (a claim the cited lines do not support).
    # They are never shown; the count tells the person some were dropped.
    refused_changes: int
    lines: list[DocumentLine]  # the text with accepted changes applied
    changes: list[ChangeOut]
    frozen: bool  # a sent copy never changes again
    sent_to: str | None
    sent_at: datetime | None
    created_at: datetime


class ChangeUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ChangeStatus  # "proposed" again is the undo


PinnedFor = Literal["company", "end_client"]


class VersionOut(BaseModel):
    """An approved tailored resume: the copy that can be downloaded, sent and pinned."""

    document_id: UUID
    job_id: UUID
    job_title: str
    company: str | None
    end_client: str | None  # when the posting names one ("End client: Example Bank")
    status: Literal["approved", "sent"]
    approved_at: datetime
    pinned_for: list[PinnedFor]


class VersionListOut(BaseModel):
    items: list[VersionOut]
    next_cursor: str | None


class PinIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: PinnedFor  # pin it for this version's company, or for its end client


class PinOut(BaseModel):
    document_id: UUID
    on: PinnedFor
    name: str  # the company or end client as this job names it


class UsageItem(BaseModel):
    feature: Literal["tailor"]
    period: Literal["day", "month"]  # today (UTC) or this calendar month (UTC)
    used: int
    limit: int
    resets_at: datetime


class UsageOut(BaseModel):
    """Counts and dates only: never credits, money or tokens."""

    ai_paused: bool
    ai_provider: Literal["anthropic", "local"]
    ai_label: str  # "Claude" or "free model on this Mac (<model>)"
    ai_reachable: bool | None  # local only: does the model server answer; null for Claude
    items: list[UsageItem]


class AiPauseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ai_paused: bool


class ParserViewFields(BaseModel):
    name: str | None
    email: str | None
    phone: str | None
    links: list[str]
    sections: list[str]  # section headings, in order
    dates: int  # years found


class ParserViewOut(BaseModel):
    """CO-ATS-03: what a parser reads back from the exported Word file. A parse check only: it
    never says the resume passes an ATS."""

    readable: bool
    parse_score: int | None = Field(
        description="0-100 for the fields and order that survived; null when it cannot be read"
    )
    label: str = Field(description="Good, Fair or Check; or why there is no score")
    lines: list[str] = Field(description="The text read back, in reading order")
    fields: ParserViewFields
    columns: int
    unreadable_lines: int = Field(description="Lines of the document not found in the read-back")
    size_bytes: int
    over_size_limit: bool = Field(description="Over 2.5 MB: Greenhouse cannot parse it")


class KeywordItem(BaseModel):
    name: str
    need: Literal["must", "nice", "listed"]
    quote: str = Field(description="The posting's own words it came from")
    status: Literal["shown", "missing_with_evidence", "missing"] = Field(
        description="shown: the document names it (synonyms count); missing_with_evidence: you"
        " have proof, tailor again; missing: no proof, add it only if true (I have this)"
    )
    proof: Literal["proven", "mentioned", "none"] | None
    stories: int


class KeywordCount(BaseModel):
    shown: int
    total: int


class KeywordCheckOut(BaseModel):
    """CO-ATS-01/02: the job's skills against the document. Parts, label first; never a pass."""

    label: str = Field(description='e.g. "Good · 7 of 9 must-haves shown"')
    coverage_score: int | None = Field(
        description="0-100: must and listed skills shown; null when the posting names none"
    )
    must: KeywordCount
    listed: KeywordCount
    nice: KeywordCount
    items: list[KeywordItem]
    fixes: list[str] = Field(description="What to do, one plain sentence per missing skill")
    note: str


class VendorResumeAddedLine(BaseModel):
    text: str = Field(description="The vendor's line as written, at most 300 characters")
    skills: list[str] = Field(description="Skills the line names")
    evidence: ProofLevel = Field(
        description="The weakest proof your evidence bank has for those skills; none = not in it"
    )


class VendorResumeDateChange(BaseModel):
    employer: str
    yours: str  # "2022 to 2024", as your sent version says
    theirs: str  # as the vendor's copy says


class VendorResumeDiff(BaseModel):
    """Only differences that matter: re-wording and a different layout are left out."""

    added: list[VendorResumeAddedLine]
    dates_changed: list[VendorResumeDateChange]
    roles_changed: list[str] = Field(description="Titles changed, jobs left out or added")
    draft: str | None = Field(
        description='A polite reply asking for the fixes, gaps as "[please fill: ...]"; never'
        " sent by CareerOS. None when there is nothing to fix"
    )
    partial: bool = Field(
        description="A copy was too long to check fully: only its start was compared, and jobs"
        " left out or added are not said for the side that was cut"
    )


class VendorResumeCheckOut(VendorResumeDiff):
    version_id: UUID = Field(description="The resume version the copy was compared with")

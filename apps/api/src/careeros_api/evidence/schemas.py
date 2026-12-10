from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from careeros_api.platform.sensitive import NoSensitive

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), NoSensitive
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]


class Tool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: Name
    how_used: Text | None = None


class Metric(BaseModel):
    """A real number the person stands behind (book: "numbers only if real")."""

    model_config = ConfigDict(extra="forbid")
    value: Name
    what: Name


class Story(BaseModel):
    """CO-EVD-01: the situation, what you did, which tools and how, what you built, what changed
    (numbers only if real), who you worked with, what was hard."""

    model_config = ConfigDict(extra="forbid")
    situation: Text | None = None
    action: Text | None = None
    built: Text | None = None
    tools: Annotated[list[Tool], Field(max_length=20)] = []
    result: Text | None = None
    metrics: Annotated[list[Metric], Field(max_length=10)] = []
    collaboration: Text | None = None
    challenge: Text | None = None
    resolution: Text | None = None
    skills: Annotated[list[Name], Field(max_length=30)] = []
    where: Name | None = Field(default=None, description="The employer or project it happened at")


class EvidenceIn(Story):
    @model_validator(mode="after")
    def says_what_you_did(self) -> Self:
        if not (self.action or self.built):
            raise ValueError("say what you did or built")
        return self


class EvidencePatch(Story):
    """Only the fields sent change; verified true confirms a draft."""

    verified: bool | None = None


class EvidenceOut(Story):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    origin: Literal["typed", "resume"]
    from_interview: bool = Field(
        default=False, description="Typed as answers to the guided interview (origin typed)"
    )
    verified: bool = Field(
        description="Confirmed by the person; only confirmed items prove a skill"
    )
    source_line: int | None = Field(description="The resume line a draft came from")
    version: int
    created_at: datetime
    updated_at: datetime


ProofLevel = Literal["proven", "mentioned", "none"]


class SkillProof(BaseModel):
    skill: str
    level: ProofLevel


class EvidenceListOut(BaseModel):
    items: list[EvidenceOut] = Field(description="Oldest first")
    proof: list[SkillProof] = Field(
        description="CO-EVD-03: proven (a confirmed item shows the use), mentioned (only in a"
        " skills list or a draft), none"
    )
    drafts: int = Field(description="Items waiting for the person's confirmation")


class ImportOut(BaseModel):
    made: int = Field(description="New drafts; each needs the person's confirmation")
    message: str


class CaseStudyText(BaseModel):
    """CO-PORT-01: problem -> approach -> what I built -> result -> what I learned."""

    model_config = ConfigDict(extra="forbid")
    title: Name | None = None
    problem: Text | None = None
    approach: Text | None = None
    built: Text | None = None
    result: Text | None = None
    learned: Text | None = None
    skills: Annotated[list[Name], Field(max_length=30)] = []
    url: (
        Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^https?://\S{1,290}$")]
        | None
    ) = Field(default=None, description="A public link to the work: http or https only")


class CaseStudyIn(CaseStudyText):
    """Empty parts are filled from the confirmed stories it is built from."""

    title: Name
    evidence_ids: Annotated[list[UUID], Field(max_length=20)]


class CaseStudyPatch(CaseStudyText):
    evidence_ids: Annotated[list[UUID], Field(max_length=20)] | None = None


class CaseStudyOut(CaseStudyText):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    title: str
    evidence_ids: list[UUID]
    sources_missing: int = Field(
        default=0,
        description="Stories it was built from that are now deleted or no longer confirmed",
    )
    version: int
    created_at: datetime
    updated_at: datetime


class CaseStudyListOut(BaseModel):
    items: list[CaseStudyOut] = Field(description="Oldest first")


class EvidenceInterviewIn(BaseModel):
    """CO-EVD-04: three required answers and two optional ones, about one skill."""

    model_config = ConfigDict(extra="forbid")
    skill: Name
    built: Text
    tools_how: Text
    result: Text
    collaboration: Text | None = None
    challenge: Text | None = None


class SkillToProve(BaseModel):
    skill: str
    jobs: int = Field(description="Matching jobs of the last 30 days that name it")
    level: ProofLevel


class Question(BaseModel):
    key: Literal["built", "tools_how", "result", "collaboration", "challenge"]
    text: str
    required: bool


class EvidenceInterviewOut(BaseModel):
    skills: list[SkillToProve] = Field(description="At most 5, most needed first")
    questions: list[Question]

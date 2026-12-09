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

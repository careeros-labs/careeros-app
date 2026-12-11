from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.evidence.schemas import Name, ProofLevel, Text

BriefStatus = Literal["planned", "in_progress", "done"]


class BriefIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill: Name


class BriefPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["planned", "in_progress"] = Field(
        description="Done only with a result, through POST .../done"
    )


class BriefDoneIn(BaseModel):
    """The same questions as the guided interview: three required, two optional."""

    model_config = ConfigDict(extra="forbid")
    built: Text
    tools_how: Text
    result: Text
    collaboration: Text | None = None
    challenge: Text | None = None


class BriefOut(BaseModel):
    id: UUID
    skill: str
    status: BriefStatus
    goal: str
    steps: list[str]
    show: str = Field(description="What to show at the end")
    hours: int = Field(description="A rough guess of the hours it takes")
    evidence_id: UUID | None = Field(description="The draft story made when it was done")
    version: int
    created_at: datetime
    updated_at: datetime


class BriefListOut(BaseModel):
    items: list[BriefOut] = Field(description="Newest first")


Need = Literal["must", "nice", "listed"]
PriorityKind = Literal["skill", "years", "domain", "work_authorization", "hidden"]


class RolePriority(BaseModel):
    name: str
    weight: Literal["high", "medium", "low"]
    why: str = Field(description="Why recruiters check it")
    good_proof: str = Field(description="What convincing proof looks like")
    proof: ProofLevel = Field(description="Your proof: proven, mentioned or none")
    stories: int = Field(description="Your confirmed stories that show it")


class RoleRubricOut(BaseModel):
    role: str = Field(description="The role family, for example Data Engineer")
    target_title: str | None = Field(
        description="Your target title it came from; null when this job's title named the role"
    )
    priorities: list[RolePriority] = Field(description="8 to 15, from a fixed list per role")


class JobPriority(BaseModel):
    kind: PriorityKind
    name: str
    need: Need = Field(
        description="must or nice from the posting sentence's own words; listed when the"
        " sentence does not say"
    )
    quote: str = Field(description="The posting's own words it came from")
    why: str | None = Field(description="For a hidden priority: what the phrase points to")
    proof: ProofLevel | None = Field(
        description="Your proof; null when stories cannot prove it (work status, years)"
    )
    stories: int = Field(description="Your confirmed stories that show it")
    proof_note: str | None = Field(
        default=None,
        description='Where a "mentioned" proof comes from, e.g. "mentioned on your resume'
        " (line 6)\": a tool on a confirmed entry's Environment line (CO-PARSE-05). Never makes"
        " it proven",
    )


class JobRubricOut(BaseModel):
    role: RoleRubricOut | None = Field(description="Null when no role family fits")
    priorities: list[JobPriority] = Field(
        description="Work authorization first, then must, listed and nice"
    )
    note: str

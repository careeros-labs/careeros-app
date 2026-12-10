from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.evidence.schemas import Name, Text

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

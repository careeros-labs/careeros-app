from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

SkillPlan = Literal["learn_later", "not_for_me"]
Skill = Annotated[str, Field(min_length=1, max_length=80)]


class SkillPlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan: SkillPlan | None = Field(description="Null clears the answer")


class SkillPlanOut(BaseModel):
    skill: str
    plan: SkillPlan | None = Field(description="Null after a clear")
    updated_at: datetime | None


class SkillPlanList(BaseModel):
    items: list[SkillPlanOut]

from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints


class AssistantAskIn(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class AssistantToolUsed(BaseModel):
    tool: str = Field(description="Which tool ran, for example search_jobs")
    args: dict[str, Any] = Field(description="The checked arguments it ran with")
    summary: str = Field(description="What it looked at, in plain words")


class AssistantDraft(BaseModel):
    kind: str = Field(description="What the draft is, for example reply")
    subject: str
    body: str


class AssistantAskOut(BaseModel):
    answer: str
    tools_used: list[AssistantToolUsed]
    drafts: list[AssistantDraft] = Field(
        description="Words only. Nothing was sent or saved: the person decides"
    )

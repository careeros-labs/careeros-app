from typing import Annotated, Any, Literal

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
    certainty: Literal["Sure", "Fairly sure", "Estimate", "Not stated"] | None = Field(
        description="How far to trust the facts in the answer, set by code from where they came"
        " from, never by the model. Sure: your own records. Fairly sure: public job posts."
        " Estimate: no record was read. Not stated: the records had nothing. Empty for a draft"
        " or a refusal. These are fact words; action words (Safe to fill...) are never mixed in"
    )
    tools_used: list[AssistantToolUsed]
    drafts: list[AssistantDraft] = Field(
        description="Words only. Nothing was sent or saved: the person decides"
    )

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from careeros_api.applications import ApplicationStage, EventIn

# Same rule as the table's CHECK.
PROPOSER = r"^(system|assistant|(assistant|mcp|agent):[A-Za-z0-9_.-]{1,64})$"
PendingActionStatus = Literal["pending", "confirmed", "rejected", "expired", "undone"]


class PendingActionSaveJob(BaseModel):
    """Target: the job. Same as the person's own Save."""

    model_config = ConfigDict(extra="forbid")


class PendingActionMoveStage(BaseModel):
    """Target: the application. version is the one the assistant read; a newer one refuses."""

    model_config = ConfigDict(extra="forbid")
    stage: ApplicationStage
    version: int = Field(ge=1)

    @model_validator(mode="after")
    def not_an_offer_answer(self) -> Self:
        # Accepting is an offer decision; no assistant proposes it (book CO-AI-07: no offer tools).
        if self.stage == "accepted":
            raise ValueError("an assistant cannot propose accepted")
        return self


class PendingActionSnooze(BaseModel):
    """Target: the application. "Remind me on" a later day, as on the timeline."""

    model_config = ConfigDict(extra="forbid")
    remind_on: date

    @model_validator(mode="after")
    def within_the_snooze_limit(self) -> Self:
        EventIn(type="follow_up_snoozed", remind_on=self.remind_on)
        return self


PAYLOADS: dict[str, type[BaseModel]] = {
    "save_job": PendingActionSaveJob,
    "move_stage": PendingActionMoveStage,
    "snooze_follow_up": PendingActionSnooze,
}


class PendingActionIn(BaseModel):
    """What code (later the assistant's propose tools) may ask for. Never free text that runs:
    the payload is checked against its kind's model, and the reason is only shown."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["save_job", "move_stage", "snooze_follow_up"]
    target_id: UUID
    payload: dict[str, Any] = {}
    proposed_by: Annotated[str, StringConstraints(pattern=PROPOSER)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @model_validator(mode="after")
    def payload_fits_kind(self) -> Self:
        self.payload = PAYLOADS[self.kind].model_validate(self.payload).model_dump(mode="json")
        return self


class PendingActionOut(BaseModel):
    id: UUID
    kind: str = Field(description="What it does, e.g. save_job; new kinds may be added")
    summary: str = Field(description="What will happen, in plain words, built by CareerOS")
    proposed_by: str = Field(description="system, assistant, or assistant:/mcp:/agent:<id>")
    reason: str | None = Field(description="The proposer's own words: untrusted, show as a quote")
    status: PendingActionStatus
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None


class PendingActionListOut(BaseModel):
    items: list[PendingActionOut]

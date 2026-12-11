from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from careeros_api.apply_runs.states import RunState


def _web_link(value: str) -> str:
    if not value.startswith(("https://", "http://")):
        raise ValueError("A link must start with https:// or http://")
    return value


class ApplyRunSubmittedIn(BaseModel):
    """What the person kept from the confirmation page. Both are optional."""

    model_config = ConfigDict(extra="forbid")
    proof_text: Annotated[str, Field(min_length=1, max_length=2000)] | None = None
    proof_url: Annotated[str, Field(max_length=2000), AfterValidator(_web_link)] | None = None


class ApplyRunOut(BaseModel):
    id: UUID
    application_id: UUID
    job_id: UUID
    state: RunState
    reason: str | None = Field(description="Why a waiting run waits, in plain words")
    started_at: datetime
    finished_at: datetime | None
    proof_text: str | None
    proof_url: str | None
    failure_reason: str | None


class ApplyRunListOut(BaseModel):
    items: list[ApplyRunOut]


class ApplyRunStartIn(BaseModel):
    """Leave the body out, or send start_now: false, to start only in a lane with review off."""

    model_config = ConfigDict(extra="forbid")
    start_now: bool = Field(
        default=False, description="The person's click: start even though the lane's review is on"
    )

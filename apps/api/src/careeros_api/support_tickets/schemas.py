from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive

TicketState = Literal["open", "waiting_on_team", "waiting_on_user", "solved"]
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000), NoSensitive
]


class SupportTicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Text
    page: Annotated[str, StringConstraints(max_length=300, pattern=r"^/[^/]")] | None = Field(
        default=None, description="The CareerOS page the question is about, such as /applications"
    )
    record_ids: list[UUID] = Field(
        default=[], max_length=10, description="Records you chose to show the team"
    )


class SupportReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: Text


class SupportReplyOut(BaseModel):
    id: UUID
    from_team: bool
    body: str
    created_at: datetime


class SupportTicketOut(BaseModel):
    id: UUID
    question: str
    page: str | None
    record_ids: list[UUID]
    state: TicketState
    created_at: datetime
    updated_at: datetime


class SupportTicketDetailOut(SupportTicketOut):
    replies: list[SupportReplyOut] = Field(description="Oldest first")


class SupportTicketListOut(BaseModel):
    items: list[SupportTicketOut] = Field(description="Newest first")
    next_cursor: str | None

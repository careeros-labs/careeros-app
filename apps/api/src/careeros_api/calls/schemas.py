from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from careeros_api.applications import ApplicationOut
from careeros_api.contacts import LinkedApplication

WhoOwes = Literal["me", "them"]
# Ported from careeros inbox/calls.py (save_note, clean): the same lengths.
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Rate = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Told = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
PromiseText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value


class PromiseIn(_Form):
    who_owes: WhoOwes
    text: PromiseText
    due_on: date | None = None


class CallIn(_Form):
    """called_at needs its offset ("…-06:00" or "…Z"). rtr_given null = not discussed.
    application_ids: the workspace's own applications the call was about."""

    called_at: AwareDatetime
    application_ids: Annotated[list[UUID], Field(max_length=10)] = []
    notes: Notes | None = None
    told_rate: Rate | None = None
    told_availability: Told | None = None
    rtr_given: bool | None = None
    promises: Annotated[list[PromiseIn], Field(max_length=10)] = []

    @field_validator("application_ids")
    @classmethod
    def each_once(cls, value: list[UUID]) -> list[UUID]:
        """Each application once, so a replayed request always compares equal."""
        if len(set(value)) != len(value):
            raise ValueError("each application only once")
        return value


class PromiseUpdateIn(_Form):
    done: bool


# Personal data: stored only sealed (see the migration).
PRIVATE = ("notes", "told_rate", "told_availability")


class PromiseOut(BaseModel):
    id: UUID
    call_id: UUID
    who_owes: WhoOwes
    text: str
    due_on: date | None
    done_at: datetime | None
    created_at: datetime
    version: int


class CallOut(BaseModel):
    id: UUID
    contact_id: UUID
    called_at: datetime
    notes: str | None
    told_rate: str | None
    told_availability: str | None
    rtr_given: bool | None
    applications: list[LinkedApplication]
    promises: list[PromiseOut]
    created_at: datetime
    version: int


class CallListOut(BaseModel):
    items: list[CallOut]


class ToldOut(BaseModel):
    """What the user told this contact last, and the different value told before it, if any."""

    value: str
    called_at: datetime
    before: str | None


class ToldSummary(BaseModel):
    rate: ToldOut | None
    availability: ToldOut | None


class BriefingOut(BaseModel):
    """Before a call: the applications with this contact (linked or talked about) and their
    stages, the last call, open promises (oldest due first) and what the user told them."""

    applications: list[ApplicationOut]
    last_call: CallOut | None
    open_promises: list[PromiseOut]
    told: ToldSummary

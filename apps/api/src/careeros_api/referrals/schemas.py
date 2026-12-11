from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

from careeros_api.contacts import LinkedApplication

# asked → agreed → submitted, or declined / no answer.
ReferralStatus = Literal["asked", "agreed", "submitted", "declined", "no_answer"]
Company = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value


class ReferralIn(_Form):
    """To an application of the workspace, or to a company by name (at least one)."""

    application_id: UUID | None = None
    company: Company | None = None
    asked_on: date
    status: ReferralStatus = "asked"
    note: Note | None = None
    thank_you_on: date | None = None

    @model_validator(mode="after")
    def names_what(self) -> Self:
        if self.application_id is None and self.company is None:
            raise ValueError("send application_id or company")
        return self


class ReferralUpdateIn(_Form):
    """Only the fields sent change. thanked true stamps the thank-you as sent; false clears it."""

    status: ReferralStatus | None = None
    note: Note | None = None
    thank_you_on: date | None = None
    thanked: bool | None = None


# Personal data: stored only sealed (see the migration).
PRIVATE = ("company", "note")


class ContactRef(BaseModel):
    id: UUID
    name: str


class ReferralOut(BaseModel):
    id: UUID
    contact: ContactRef
    application: LinkedApplication | None
    company: str | None
    asked_on: date
    status: ReferralStatus
    note: str | None
    thank_you_on: date | None
    thanked_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class ReferralListOut(BaseModel):
    items: list[ReferralOut]


class RepeatCheckOut(BaseModel):
    """recent_ask_on: the newest ask of this person in the 30 days up to `on`; ask_again_on: the
    day that warning ends. Both null when the person has not been asked lately."""

    recent_ask_on: date | None
    ask_again_on: date | None

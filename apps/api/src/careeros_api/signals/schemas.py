from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

# award: a public US federal contract award (USAspending) to a company that may staff it soon.
# mine: a signal the person noted themselves (news, a talk, a funding round).
SignalKind = Literal["award", "mine"]

Company = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Summary = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def _web_link(value: str) -> str:
    if not value.lower().startswith(("https://", "http://")):
        raise ValueError("must be an http(s) link")
    return value


Link = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=500),
    AfterValidator(_web_link),
]


class HiringSignalIn(BaseModel):
    """A signal you noted yourself. It is never a job and never becomes one."""

    model_config = ConfigDict(extra="forbid")
    company: Company
    summary: Summary = Field(description="One line: what happened")
    source_url: Link | None = Field(default=None, description="Where you read it")
    happened_on: date | None = None


class HiringSignalOut(BaseModel):
    id: UUID
    kind: SignalKind
    company: str
    summary: str = Field(description="One line: what happened; an award's own description")
    source_url: str | None = Field(description="The award on usaspending.gov, or your link")
    happened_on: date | None = Field(description="The award date, or the day you gave")
    amount_usd: str | None = Field(
        description="An award's value in US dollars as the source gave it; null for yours"
    )
    created_at: datetime


class HiringSignalListOut(BaseModel):
    items: list[HiringSignalOut] = Field(description="Newest first")
    next_cursor: str | None

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.jobs.schemas import EmploymentType, PayPeriod, TaxTerm

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
# CO-PROF-05: a 4-step scale, not a yes/no.
WorkplacePreference = Literal[
    "onsite_or_remote", "onsite_preferred", "remote_preferred", "remote_only"
]


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Short


class ProfileOut(BaseModel):
    id: UUID
    name: str
    is_default: bool
    created_at: datetime


class RateFloor(BaseModel):
    """The lowest pay the user will consider, for one period. Money is Decimal, never float."""

    model_config = ConfigDict(extra="forbid")
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    period: PayPeriod


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: Annotated[list[Short], Field(max_length=20)] = []
    places: Annotated[list[Short], Field(max_length=20)] = []
    workplace: WorkplacePreference | None = None
    employment_types: Annotated[list[EmploymentType], Field(max_length=6)] = []
    tax_terms: Annotated[list[TaxTerm], Field(max_length=6)] = []
    rate_floor: RateFloor | None = None
    skills: Annotated[list[Short], Field(max_length=100)] = []


class ResumeOut(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    line_count: int
    scanned: bool  # no text found: probably an image of a page; nothing was guessed
    created_at: datetime


class ResumeLine(BaseModel):
    n: int
    text: str


class ResumeLinesOut(BaseModel):
    lines: list[ResumeLine]

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from careeros_api.jobs.schemas import EmploymentType, PayPeriod, TaxTerm
from careeros_api.matching.eligibility import WorkStatus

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


# One floor per way of being paid: a C2C rate and a W2 rate are not comparable.
FloorTaxTerm = Literal["c2c", "w2", "1099", "full_time"]


class RateFloor(BaseModel):
    """The lowest pay the user will consider for one tax term. Money is Decimal, never float."""

    model_config = ConfigDict(extra="forbid")
    tax_term: FloorTaxTerm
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
    rate_floors: Annotated[list[RateFloor], Field(max_length=4)] = []
    skills: Annotated[list[Short], Field(max_length=100)] = []
    # The person's own US work status (their word, never guessed); None = not set.
    # Immigration status is sensitive: stored only with the person's explicit OK, sent in the same
    # request, and never sent to an AI step.
    work_status: WorkStatus | None = None
    work_status_consent: bool = False

    @field_validator("rate_floors")
    @classmethod
    def one_floor_per_tax_term(cls, floors: list[RateFloor]) -> list[RateFloor]:
        terms = [floor.tax_term for floor in floors]
        if len(terms) != len(set(terms)):
            raise ValueError("one rate floor per tax term")
        return floors


class ResumeOut(BaseModel):
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    line_count: int
    scanned: bool  # no text found: probably an image of a page; nothing was guessed
    created_at: datetime
    already_uploaded: bool = False  # the same file was uploaded before; this is that earlier copy


class ResumeLine(BaseModel):
    n: int
    text: str


class ResumeLinesOut(BaseModel):
    lines: list[ResumeLine]

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from careeros_api.jobs.schemas import EmploymentType, PayPeriod, TaxTerm
from careeros_api.matching.eligibility import WorkStatus
from careeros_api.matching.fit import LADDER, LadderLevel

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


MAX_SKILLS = 100


class SkillIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill: Short


class SkillsOut(BaseModel):
    skills: list[str]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titles: Annotated[list[Short], Field(max_length=20)] = []
    places: Annotated[list[Short], Field(max_length=20)] = []
    workplace: WorkplacePreference | None = None
    employment_types: Annotated[list[EmploymentType], Field(max_length=6)] = []
    tax_terms: Annotated[list[TaxTerm], Field(max_length=6)] = []
    rate_floors: Annotated[list[RateFloor], Field(max_length=4)] = []
    skills: Annotated[list[Short], Field(max_length=MAX_SKILLS)] = []
    # The person's own US work status (their word, never guessed); None = not set.
    # Immigration status is sensitive: stored only with the person's explicit OK, sent in the same
    # request, and never sent to an AI step.
    work_status: WorkStatus | None = None
    work_status_consent: bool = False
    # Level range on the ladder (internship .. principal); either end may stay open.
    level_floor: LadderLevel | None = None
    level_ceiling: LadderLevel | None = None

    @field_validator("rate_floors")
    @classmethod
    def one_floor_per_tax_term(cls, floors: list[RateFloor]) -> list[RateFloor]:
        terms = [floor.tax_term for floor in floors]
        if len(terms) != len(set(terms)):
            raise ValueError("one rate floor per tax term")
        return floors

    @model_validator(mode="after")
    def floor_not_above_ceiling(self) -> Preferences:
        if (
            self.level_floor
            and self.level_ceiling
            and LADDER.index(self.level_floor) > LADDER.index(self.level_ceiling)
        ):
            raise ValueError("level_floor is above level_ceiling")
        return self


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


Phone = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=30, pattern=r"^\+?[0-9(][0-9 ().-]{5,28}[0-9]$"
    ),
]
Link = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class ContactDetails(BaseModel):
    """The person's own contact facts, for filling forms. Email is not here: it is the sign-in
    address. Links are checked in the service (public http(s), and the right site)."""

    model_config = ConfigDict(extra="forbid")
    first_name: Short | None = None
    last_name: Short | None = None
    phone: Phone | None = None
    # A phone number is stored only with the person's OK, sent in the same request.
    phone_consent: bool = False
    city: Short | None = None
    state: Short | None = None
    country: Short | None = None
    linkedin_url: Link | None = None
    github_url: Link | None = None
    website_url: Link | None = None
    years_experience: Annotated[int, Field(ge=0, le=60)] | None = None
    current_title: Short | None = None
    current_company: Short | None = None

    @field_validator("*", mode="before")
    @classmethod
    def blank_is_none(cls, value: object) -> object:
        """An emptied form box means "not set", not a 422."""
        return None if isinstance(value, str) and not value.strip() else value


class FillSnapshot(BaseModel):
    """What the browser extension may fill. Never work status, consents, legal answers, IDs,
    bank data or resume text. Unknown = null, never guessed."""

    first_name: str | None
    last_name: str | None
    full_name: str | None
    email: str | None
    phone: str | None
    city: str | None
    state: str | None
    country: str | None
    linkedin_url: str | None
    github_url: str | None
    website_url: str | None
    years_experience: int | None
    current_title: str | None
    current_company: str | None
    rate_expectation: RateFloor | None

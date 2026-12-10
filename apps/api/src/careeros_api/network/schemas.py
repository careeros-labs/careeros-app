from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.insights.schemas import Rate
from careeros_api.platform.sensitive import NoSensitive
from careeros_api.rtr.schemas import RtrOut

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]
VendorKind = Literal["prime_vendor", "staffing_agency", "implementation_partner", "consulting_firm"]
Notes = Annotated[str | None, Field(max_length=4000), NoSensitive]
Reason = Annotated[str | None, Field(max_length=500), NoSensitive]


class VendorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    kind: VendorKind | None = None
    notes: Notes = None
    avoid: bool = False
    avoid_reason: Reason = None


class VendorPatch(BaseModel):
    """Send only what changes; send null to clear kind, notes or avoid_reason."""

    model_config = ConfigDict(extra="forbid")
    kind: VendorKind | None = None
    notes: Notes = None
    avoid: bool | None = None
    avoid_reason: Reason = None


class VendorScorecard(BaseModel):
    """Counted from the user's own RTR ledger; facts, never a verdict."""

    rtrs: int
    active_rtrs: int
    first_rtr_at: datetime | None
    last_rtr_at: datetime | None
    end_clients: list[str] = Field(description="Distinct end clients named, newest first, max 10")
    min_rate_per_hour: Decimal | None
    max_rate_per_hour: Decimal | None
    submissions: int = Field(description="RTRs whose job you also have an application for")
    replies: int = Field(description="Of those, how many got an answer (a reply stage or a reply)")
    reply_rate: Rate = Field(
        description="replies of submissions, by the insights small-number rule"
    )
    interviews: int = Field(
        default=0,
        description="Of the submissions, how many reached an interview (a stage from interview"
        " on, or a booked round)",
    )


class VendorMailOut(BaseModel):
    """From the person's own mail and applications only; never a rating."""

    last_at: datetime | None = Field(
        default=None, description="The newest mail from the vendor's own domain"
    )
    jobs_30d: int = Field(
        default=0, description="Distinct jobs its requirement mails carried in the last 30 days"
    )
    median_reply_hours: float | None = Field(
        default=None,
        description="Median hours from applying to the first answer; null below 5 timed answers",
    )
    replies_timed: int = Field(default=0, description="Answers with a time, for the median")


class VendorOut(BaseModel):
    id: UUID
    name: str
    kind: VendorKind | None
    notes: str | None
    avoid: bool
    avoid_reason: str | None
    created_at: datetime
    scorecard: VendorScorecard
    mail: VendorMailOut = Field(default_factory=VendorMailOut)


class VendorListOut(BaseModel):
    items: list[VendorOut]


class VendorDetail(VendorOut):
    rtrs: list[RtrOut] = Field(description="Every RTR with this vendor, newest signed first")

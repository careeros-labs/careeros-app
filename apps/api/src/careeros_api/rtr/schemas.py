from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive
from careeros_api.trust.schemas import VendorTrust

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]
# Expired is not stored: an active RTR past its expiry date reads as expired.
RtrStatus = Literal["active", "expired", "withdrawn"]
RtrTaxTerm = Literal["c2c", "w2", "1099"]


class RtrCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vendor: Name
    title: Name
    end_client: Name | None = None
    job_id: UUID | None = None


class RtrIn(RtrCheckIn):
    prime_vendor: Name | None = None
    rate_per_hour: Annotated[Decimal | None, Field(ge=0, le=10000, decimal_places=2)] = None
    tax_term: RtrTaxTerm | None = None
    signed_at: datetime | None = Field(default=None, description="Default: now")
    expires_on: date | None = Field(default=None, description="Default: 90 days after signed_at")
    rtr_text: Annotated[str | None, Field(max_length=20000), NoSensitive] = None
    mail_message_id: UUID | None = Field(
        default=None,
        description="The vendor mail this RTR was logged from; its text joins the proof",
    )
    blanket: bool = Field(default=False, description="The vendor asked for every job at a client")
    notes: Annotated[str | None, Field(max_length=2000), NoSensitive] = None
    override_reason: Annotated[
        str | None,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
        NoSensitive,
        Field(description="Log it although another vendor holds this opening (skips the 409)"),
    ] = None


class RtrPatch(BaseModel):
    """The signed record never changes; only its status and the user's notes do."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["withdrawn"] | None = None
    notes: Annotated[str | None, Field(max_length=2000), NoSensitive] = None


class RtrOut(BaseModel):
    id: UUID
    vendor: str
    prime_vendor: str | None
    end_client: str | None
    client_unknown: bool
    title: str
    job_id: UUID | None
    mail_message_id: UUID | None
    rate_per_hour: Decimal | None
    tax_term: RtrTaxTerm | None
    signed_at: datetime
    expires_on: date
    rtr_text: str | None
    blanket: bool
    notes: str | None
    status: RtrStatus
    override_reason: str | None
    created_at: datetime


class RtrListOut(BaseModel):
    items: list[RtrOut]
    next_cursor: str | None


class RtrCheckOut(BaseModel):
    conflicts: list[RtrOut] = Field(description="Other vendors' active RTRs for the same opening")
    client_unknown: bool
    blocked: bool = Field(
        description="A holder has the same job or opening: logging another vendor is refused"
    )
    vendor_avoided: bool = Field(
        default=False, description="The user marked this vendor avoid; a warning, never a block"
    )
    avoid_reason: str | None = None
    vendor_trust: VendorTrust = Field(
        description="The vendor's trust line; a warning, never a block"
    )

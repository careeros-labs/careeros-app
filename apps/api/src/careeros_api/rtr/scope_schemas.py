from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.rtr.schemas import Name, RtrTaxTerm

RtrScopeWarningCode = Literal["client", "many_clients", "req", "rate", "time", "any_position"]


class RtrScopeWarning(BaseModel):
    code: RtrScopeWarningCode
    text: str


class RtrScopeCheckIn(BaseModel):
    """The RTR text the person was asked to sign, and what they know about the job."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=20000)]
    vendor: Name | None = None
    end_client: Name | None = None
    rate_per_hour: Annotated[Decimal | None, Field(ge=0, le=10000, decimal_places=2)] = None
    tax_term: RtrTaxTerm | None = None


class RtrScopeCheckOut(BaseModel):
    warnings: list[RtrScopeWarning] = Field(description="A warning, never a block")
    suggested_wording: str | None = Field(
        description="Narrower wording to copy, when there is a warning. Unknown values are"
        " '[please fill: ...]' gaps."
    )


class RtrScopeConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mail_message_id: UUID | None = Field(default=None, description="The mail that confirms it")


class RtrScopeOut(BaseModel):
    check: RtrScopeCheckOut | None = Field(description="Null when no RTR text was saved")
    confirmation_draft: str = Field(description="A reply the person copies; CareerOS never sends")
    confirmed_at: datetime | None = Field(description="Null while waiting for the vendor")
    mail_message_id: UUID | None
    vendor_confirmed: int = Field(description="This vendor's active RTRs that it confirmed")
    vendor_rtrs: int = Field(
        description="This vendor's active RTRs (not withdrawn, not expired): '2 of 5 confirmed'"
    )

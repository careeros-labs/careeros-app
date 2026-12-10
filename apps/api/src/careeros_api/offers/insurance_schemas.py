from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive

InsuranceKind = Literal[
    "general_liability", "professional_liability", "workers_comp", "cyber", "other"
]
PolicyStatus = Literal["ok", "expiring", "expired"]
RequirementStatus = Literal["ok", "missing", "too_low", "expiring", "expired"]
Insurer = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]
PolicyNumber = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
Limit = Annotated[Decimal, Field(gt=0, le=100_000_000, decimal_places=2)]


class InsurancePolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: InsuranceKind
    insurer: Insurer
    policy_number: PolicyNumber | None = None
    limit_amount: Limit = Field(description="Cover per claim, in dollars")
    expires_on: date


class InsurancePolicyPatch(BaseModel):
    """Send only what changes; null clears the policy number."""

    model_config = ConfigDict(extra="forbid")
    insurer: Insurer | None = None
    policy_number: PolicyNumber | None = None
    limit_amount: Limit | None = None
    expires_on: date | None = None


class InsurancePolicyOut(BaseModel):
    id: UUID
    kind: InsuranceKind
    insurer: str
    policy_number: str | None = Field(
        description='Sealed at rest. Only getPolicy shows it whole; elsewhere "•••• 4821"'
    )
    limit_amount: Decimal
    currency: Literal["USD"] = "USD"
    expires_on: date
    status: PolicyStatus = Field(description="expiring: 30 days or fewer left (UTC today)")
    days_left: int
    created_at: datetime


class InsurancePolicyListOut(BaseModel):
    items: list[InsurancePolicyOut] = Field(description="Soonest expiry first")


class InsuranceRequirementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: InsuranceKind
    minimum_amount: Limit = Field(description="The cover per claim the client or vendor asks for")


class InsuranceRequirementOut(BaseModel):
    id: UUID
    kind: InsuranceKind
    minimum_amount: Decimal
    status: RequirementStatus
    policy: InsurancePolicyOut | None = Field(
        description="Your policy of this kind that covers it best"
    )
    message: str


class ContractInsuranceOut(BaseModel):
    contract_id: UUID
    requirements: list[InsuranceRequirementOut]

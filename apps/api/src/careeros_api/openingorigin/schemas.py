from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

OpeningOriginTerm = Literal["w2", "c2c", "1099"]


class OpeningOriginCopyOut(BaseModel):
    job_id: UUID
    vendor: str | None = Field(description="The vendor's name as its mail gave it")
    arrived_at: datetime


class OpeningOriginRateOut(BaseModel):
    """The highest hourly rate one vendor stated for this tax term. Never a client bill rate."""

    tax_term: OpeningOriginTerm
    amount: str
    currency: str
    vendor: str | None


class OpeningOriginOut(BaseModel):
    copies: int = Field(
        description="Vendor copies of this opening compared; under 2: nothing shown"
    )
    likely_first: OpeningOriginCopyOut | None = Field(
        description="The copy likely closest to the client (a guess); null when the signals"
        " disagree, tie or are too weak"
    )
    reasons: list[str] = Field(description='Plain reasons for the guess, e.g. "arrived first"')
    highest_rates: list[OpeningOriginRateOut] = Field(
        description="The highest hourly rate seen per tax term and currency (W2 and C2C are never"
        " compared); not the client's bill rate, which is likely higher"
    )
    note: str

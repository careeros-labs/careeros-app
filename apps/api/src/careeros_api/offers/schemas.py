from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# 1099 and C2C use the same maths (self-employed); both are listed so a screen can name either.
TaxType = Literal["c2c", "1099", "w2", "salary"]
Label = Literal["fact", "guess", "company_claim"]


class RateAssumptions(BaseModel):
    """Leave a field out to use the default; GET-free: the defaults come back in every answer."""

    model_config = ConfigDict(extra="forbid")
    hours_per_week: Annotated[Decimal | None, Field(gt=0, le=80)] = None
    holidays: Annotated[Decimal | None, Field(ge=0, le=30)] = None
    vacation: Annotated[Decimal | None, Field(ge=0, le=60)] = None
    sick_used: Annotated[Decimal | None, Field(ge=0, le=30)] = None
    business_costs: Annotated[Decimal | None, Field(ge=0, le=100000)] = None
    net_days: Annotated[Decimal | None, Field(ge=0, le=180)] = None
    interest_rate: Annotated[Decimal | None, Field(ge=0, le=1)] = None
    employer_health: Annotated[Decimal | None, Field(ge=0, le=100000)] = None
    match_pct: Annotated[Decimal | None, Field(ge=0, le=Decimal("0.5"))] = None
    w2_health_value: Annotated[Decimal | None, Field(ge=0, le=100000)] = None
    w2_match_pct: Annotated[Decimal | None, Field(ge=0, le=Decimal("0.5"))] = None


class RateConvertIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Annotated[
        Decimal, Field(gt=0, le=10_000_000, description="Per hour; per year for salary")
    ]
    from_tax_type: TaxType
    assumptions: RateAssumptions = RateAssumptions()


class Equivalent(BaseModel):
    tax_type: TaxType
    amount: Decimal | None = Field(description="null when no rate of this type is worth as much")
    note: str | None = None
    currency: Literal["USD"] = "USD"
    period: Literal["hour", "year"]


class BenchCase(BaseModel):
    bench_weeks: int = Field(description="Unpaid weeks between contracts a year (contract types)")
    paid_hours: Decimal = Field(description="Hours a contractor is paid for in a year")
    yearly_value: Decimal = Field(description="The salary that would leave you in the same place")
    equivalents: list[Equivalent]


class AssumptionOut(BaseModel):
    name: str
    value: Decimal
    editable: bool
    label: Label
    source_url: str | None
    checked_on: date | None


class RateConvertOut(BaseModel):
    from_tax_type: TaxType
    amount: Decimal
    cases: list[BenchCase] = Field(description="0, 4 and 8 bench weeks: a range, never one number")
    assumptions: list[AssumptionOut]
    note: str

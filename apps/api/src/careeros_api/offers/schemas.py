from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive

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


OfferTaxType = Literal["c2c", "1099", "w2", "salary"]
OfferStatus = Literal["open", "declined"]
OfferFlag = Literal[
    "pay_when_paid",
    "net_60_or_more",
    "three_or_more_layers",
    "client_unknown",
    "below_rate_floor",
]
OfferName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), NoSensitive
]


class OfferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID | None = None
    rtr_id: UUID | None = None
    vendor_chain: Annotated[
        list[OfferName], Field(max_length=6, description="Your contact's firm first, then up")
    ] = []
    end_client: OfferName | None = None
    rate_amount: Annotated[
        Decimal, Field(gt=0, le=10_000_000, description="Per hour; salary per year")
    ]
    rate_currency: Literal["USD"] = "USD"
    tax_term: OfferTaxType
    net_days: Annotated[int | None, Field(ge=0, le=180)] = None
    pay_when_paid: bool = False
    start_date: date | None = None
    duration_months: Annotated[int | None, Field(ge=1, le=60)] = None
    reply_by: date | None = None
    notes: Annotated[str | None, Field(max_length=4000), NoSensitive] = None


class OfferPatch(BaseModel):
    """Send only what changes; null clears an optional field."""

    model_config = ConfigDict(extra="forbid")
    vendor_chain: Annotated[list[OfferName] | None, Field(max_length=6)] = None
    end_client: OfferName | None = None
    rate_amount: Annotated[Decimal | None, Field(gt=0, le=10_000_000)] = None
    tax_term: OfferTaxType | None = None
    net_days: Annotated[int | None, Field(ge=0, le=180)] = None
    pay_when_paid: bool | None = None
    start_date: date | None = None
    duration_months: Annotated[int | None, Field(ge=1, le=60)] = None
    reply_by: date | None = None
    status: OfferStatus | None = None
    notes: Annotated[str | None, Field(max_length=4000), NoSensitive] = None


class OfferOut(BaseModel):
    id: UUID
    application_id: UUID | None
    rtr_id: UUID | None
    vendor_chain: list[str]
    layers: int
    end_client: str | None
    client_unknown: bool
    rate_amount: Decimal
    rate_currency: Literal["USD"]
    rate_period: Literal["hour", "year"]
    tax_term: OfferTaxType
    net_days: int | None
    pay_when_paid: bool
    start_date: date | None
    duration_months: int | None
    reply_by: date | None
    status: OfferStatus
    notes: str | None
    created_at: datetime
    contract: OfferContract | None = Field(
        default=None, description="The contract it became when accepted; null before"
    )


class OfferContract(BaseModel):
    id: UUID
    undo_until: datetime | None = Field(description="Accept can be undone until then; null after")


class OfferListOut(BaseModel):
    items: list[OfferOut]
    next_cursor: str | None


class OfferValue(BaseModel):
    bench_weeks: int
    yearly_value: Decimal


class OfferCompared(BaseModel):
    offer: OfferOut
    values: list[OfferValue] = Field(description="Yearly value at 0, 4 and 8 bench weeks")
    contract_value: Decimal | None = Field(
        description="Yearly value at 4 bench weeks x months / 12; null without a duration"
    )
    flags: list[OfferFlag]
    cash_gap: Decimal | None = Field(
        description="Dollars to carry before the first payment (an estimate, not advice): paid"
        " hours at 4 bench weeks x rate x (15 + 5 + net days) / 365. null for salary and W2"
        " (payroll) and when the card has no net days"
    )


class OfferCompareOut(BaseModel):
    items: list[OfferCompared]
    note: str


ContractStatus = Literal["active", "ended", "extended", "cut_early", "converted"]


class AcceptIn(BaseModel):
    """Leave out a date to copy it from the offer (end = start + duration)."""

    model_config = ConfigDict(extra="forbid")
    start_date: date | None = None
    end_date: date | None = None


class RateChange(BaseModel):
    amount: Decimal
    currency: Literal["USD"]
    period: Literal["hour", "year"]
    tax_term: OfferTaxType
    from_date: date | None = Field(description="When this rate starts; null when not known")


class ContractOut(BaseModel):
    id: UUID
    offer_id: UUID | None
    application_id: UUID | None
    client: str | None
    vendor_chain: list[str]
    rate_history: list[RateChange] = Field(description="Oldest first; the last one is current")
    start_date: date | None
    end_date: date | None
    status: ContractStatus
    net_days: int | None
    created_at: datetime
    undo_until: datetime | None = Field(description="Accept can be undone until then; null after")
    end_reason: str | None = None
    extensions: list[ExtensionOut] = Field(default=[], description="Oldest first")
    version: int = Field(description="Send it back as If-Match; it grows by 1 per change")


class ContractListOut(BaseModel):
    items: list[ContractOut]
    next_cursor: str | None


class ExtensionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    end_date: date
    rate_amount: Annotated[Decimal | None, Field(gt=0, le=10_000_000)] = None
    from_date: date | None = Field(default=None, description="When the new rate starts")


class ExtensionOut(BaseModel):
    id: UUID
    end_date: date
    rate_amount: Decimal | None
    from_date: date | None
    created_at: datetime


class ContractPatch(BaseModel):
    """Extended is set by adding an extension, never here."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["ended", "cut_early", "converted"] | None = None
    end_reason: Annotated[str | None, Field(max_length=500), NoSensitive] = None


class ReminderOut(BaseModel):
    contract_id: UUID
    client: str | None
    end_date: date
    due_on: date
    days_before: Literal[60, 45, 30, 0]
    no_extension: bool = Field(description="At 45 days: no written extension yet")
    message: str


class ReminderListOut(BaseModel):
    items: list[ReminderOut]


TermItem = Literal[
    "payment_terms",
    "pay_when_paid",
    "termination_notice",
    "non_compete",
    "non_solicit",
    "right_to_hire_fee",
    "insurance",
    "hours_cap",
    "renewal",
    "intellectual_property",
    "exclusivity",
]
TermState = Literal["unchecked", "in_contract", "not_in_contract", "ask"]


class TermsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: Annotated[dict[TermItem, TermState], Field(min_length=1)]


class TermOut(BaseModel):
    item: TermItem
    label: str
    what_to_check: str
    state: TermState


class TermsOut(BaseModel):
    contract_id: UUID
    items: list[TermOut] = Field(description="Always all 11, in a fixed order")
    checked: int = Field(description="Items no longer unchecked")
    to_ask: int = Field(description="Items marked ask")
    note: str
    version: int = Field(description="The contract's version; send it back as If-Match")


class CounterDraftOut(BaseModel):
    """CO-OFR-06: a draft reply asking for a higher number. Nothing is sent."""

    ask: Decimal = Field(description="The number the draft asks for")
    tax_term: OfferTaxType
    period: Literal["hour", "year"]
    floor: Decimal | None = Field(description="Your floor in this offer's terms, if you set one")
    floor_worked_out: bool = Field(
        description="The floor came from another tax term through the rate converter"
    )
    reasons: list[str] = Field(description="Up to two lines from your confirmed stories")
    text: str = Field(description="The draft to copy; it never mentions another offer")
    walk_away: str | None = Field(description="Private: your lowest number, never in the text")


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=60_000, description="Pasted contract text")]


class ScanHit(BaseModel):
    key: str
    label: str
    count: int
    excerpts: list[str] = Field(description="Up to 3 short pieces of the text around the word")


class ScanOut(BaseModel):
    hits: list[ScanHit]
    note: str
    ai_used: Literal[False] = Field(description="Fixed word lists only; no AI cost")

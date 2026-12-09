from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.platform.sensitive import NoSensitive

InvoiceStatus = Literal["draft", "open", "overdue", "paid", "short_paid"]
# No control characters: the number goes into a reminder's subject line, where a line break could
# add mail headers the day a draft is ever sent.
Number = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
    NoSensitive,
]
Money = Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)]


class InvoiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_id: UUID
    number: Number
    period_start: date
    period_end: date
    hours: Annotated[Decimal | None, Field(gt=0, le=1000, decimal_places=2)] = None
    amount: Money
    sent_on: date | None = None
    net_days: Annotated[int | None, Field(ge=0, le=180, description="Default: the contract's")] = (
        None
    )


class InvoicePatch(BaseModel):
    """Send only what changes. paid_on without paid_amount means paid in full."""

    model_config = ConfigDict(extra="forbid")
    number: Number | None = None
    hours: Annotated[Decimal | None, Field(gt=0, le=1000, decimal_places=2)] = None
    amount: Money | None = None
    sent_on: date | None = None
    net_days: Annotated[int | None, Field(ge=0, le=180)] = None
    paid_on: date | None = None
    paid_amount: Money | None = None


class InvoiceOut(BaseModel):
    id: UUID
    contract_id: UUID
    client: str | None
    number: str
    period_start: date
    period_end: date
    hours: Decimal | None
    amount: Decimal
    currency: Literal["USD"]
    sent_on: date | None
    net_days: int | None = Field(description="The invoice's own, else the contract's")
    due_on: date | None = Field(description="sent_on + net_days; null when either is missing")
    paid_on: date | None
    paid_amount: Decimal | None
    status: InvoiceStatus
    days_late: int = Field(description="Overdue: days past due today; paid: days paid after due")
    created_at: datetime


class InvoiceListOut(BaseModel):
    items: list[InvoiceOut]
    next_cursor: str | None


class MonthTotal(BaseModel):
    month: str = Field(description="YYYY-MM of the period end (the month the work was done)")
    invoiced: Decimal
    paid: Decimal
    owed: Decimal = Field(description="Sent and not yet paid in full")


class InvoiceSummaryOut(BaseModel):
    months: list[MonthTotal] = Field(description="Newest month first")
    currency: Literal["USD"] = "USD"


class ReminderDraftOut(BaseModel):
    subject: str
    body: str
    note: str = "A draft for you to copy. CareerOS never sends it."

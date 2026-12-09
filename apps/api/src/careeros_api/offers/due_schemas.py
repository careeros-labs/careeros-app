from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

DueKind = Literal["insurance_expiring", "contract_ending", "timesheet_waiting", "invoice_overdue"]


class DueItem(BaseModel):
    kind: DueKind
    due_on: date = Field(description="The day it is about: expiry, end, submit or due date")
    title: str
    message: str
    contract_id: UUID | None = None
    policy_id: UUID | None = None
    invoice_id: UUID | None = None
    timesheet_id: UUID | None = None


class DueListOut(BaseModel):
    items: list[DueItem] = Field(description="Soonest first; read only")

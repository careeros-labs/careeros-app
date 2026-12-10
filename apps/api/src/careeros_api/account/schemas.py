from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# preparing: the worker is building it; ready: the file can be fetched until expires_at;
# expired: the 24 hours are over; failed: it was not ready within a day (ask again).
ExportStatus = Literal["preparing", "ready", "expired", "failed"]


class ExportOut(BaseModel):
    id: UUID
    status: ExportStatus
    requested_at: datetime
    ready_at: datetime | None
    expires_at: datetime | None


class DeletionOut(BaseModel):
    """A pending account deletion: everything is erased at due_at unless it is cancelled first."""

    requested_at: datetime
    due_at: datetime


class DataCount(BaseModel):
    key: str = Field(
        description="The kind of record, stable for the web to pick (e.g. mail_messages)"
    )
    label: str = Field(description="In plain words, singular or plural to match the count")
    count: int


class DataCountsOut(BaseModel):
    items: list[DataCount] = Field(description="Only kinds the person has, in a fixed order")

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


class ConsentLogItem(BaseModel):
    id: UUID
    kind: str = Field(description="What the consent is for, as stored (e.g. terms)")
    label: str = Field(description="In plain words; the kind itself when there are none yet")
    grantee: str = Field(description="Who got the OK: careeros, or a vendor's name")
    version: str | None = Field(description="The notice version the person saw, if any")
    given_at: datetime
    withdraw_path: str | None = Field(
        description="The web page where this OK can be withdrawn; null when it cannot be there"
    )


class ConsentLogOut(BaseModel):
    items: list[ConsentLogItem] = Field(description="The person's own consents, newest first")

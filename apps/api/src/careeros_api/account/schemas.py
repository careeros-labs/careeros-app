from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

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

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SourceHealth(BaseModel):
    id: UUID
    company: str
    reader: str = Field(description="greenhouse, lever, ashby, workday, ...")
    url: str
    tier: Literal["hot", "normal", "cold"]
    status: Literal["ok", "failing", "paused"]
    last_read_at: datetime | None = Field(description="Last good read")
    next_read_at: datetime | None = Field(description="null while paused")
    jobs: int = Field(description="Active public jobs on this board")
    jobs_today: int = Field(description="Of those, first seen in the last 24 hours")
    last_error: str | None = Field(description="Why the last read failed, in plain words")
    fail_count: int = Field(description="Failed reads in a row; paused after 6")

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

# Ported from careeros careeros/web/pages/career_tools.py (private journal, at most 4000 chars).
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class JournalEntryIn(BaseModel):
    """Only words: no mood score, no tags. Nothing here is read by AI or counted."""

    model_config = ConfigDict(extra="forbid")
    text: Text


class JournalEntryOut(BaseModel):
    id: UUID
    text: str
    created_at: datetime
    updated_at: datetime


class JournalListOut(BaseModel):
    items: list[JournalEntryOut]
    next_cursor: str | None

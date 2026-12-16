from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class MemoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Text


class MemoryOut(BaseModel):
    id: UUID
    text: str
    # Where it came from, in words: "Your edit to a cover note, 3 Dec".
    source: str
    created_at: datetime
    updated_at: datetime


class MemorySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    learn_from_edits: bool


class MemoriesOut(BaseModel):
    items: list[MemoryOut]
    learn_from_edits: bool

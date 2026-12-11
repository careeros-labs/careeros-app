from datetime import datetime

from pydantic import BaseModel


class UsageLeftItem(BaseModel):
    key: str  # tailorings, auto_applies, screening_answers
    label: str
    used: int
    limit: int
    resets_at: datetime  # the person's next local midnight (saved time zone), else 00:00 UTC


class UsageLeftOut(BaseModel):
    """Counts and dates only: never credits, money or tokens."""

    items: list[UsageLeftItem]

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Pay:
    """Pay exactly as the source gave it. period is hour/day/week/month/year or unknown."""

    min: Decimal | None
    max: Decimal | None
    currency: str | None
    period: str
    raw_text: str


@dataclass(frozen=True)
class RawJob:
    """One posting as a board reader found it, before any of our rules run."""

    source_job_id: str
    title: str
    url: str
    text: str
    apply_url: str | None = None
    locations: tuple[str, ...] = ()
    workplace: str | None = None
    workplace_quote: str | None = None  # the source's own words; None when it only gave a flag
    employment: str | None = None
    pay: Pay | None = None
    posted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from careeros_api.evidence.schemas import Name

Link = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class HiringEventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    on: date
    place: Name | None = None
    online: bool = False
    url: Link | None = Field(default=None, description="A public http(s) page; shown, never opened")


class HiringEventOut(BaseModel):
    id: UUID | None = Field(description="Only events you added have one (and can be removed)")
    title: str
    on: date | None = Field(description="null when the mail or post names no day near the event")
    place: str | None
    online: bool
    url: str | None
    source: Literal["typed", "mail", "job"]
    source_text: str = Field(description="Where it came from, in plain words")
    mail_id: UUID | None
    job_id: UUID | None


class HiringEventListOut(BaseModel):
    items: list[HiringEventOut] = Field(description="Upcoming, soonest first; no-day ones last")

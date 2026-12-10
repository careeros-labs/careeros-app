from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.evidence.schemas import Name, SkillProof


class CardLink(BaseModel):
    label: str
    url: str


class BenchCardOut(BaseModel):
    """What a vendor needs to submit the person, from their own records only. Never an SSN, birth
    date, visa number or ID copy. Nothing is sent: the person prints, copies or downloads it."""

    name: str | None
    title: str | None
    work_status: str | None = Field(description="Only as the person stored it, with their OK")
    years_experience: int | None
    available_from: str | None
    notice: str | None
    location: str | None
    workplace: str | None
    relocate: bool | None
    skills: list[SkillProof] = Field(description="Proven first, at most 8")
    highlights: list[str] = Field(description="At most 3, from case studies with confirmed sources")
    links: list[CardLink]
    missing: list[str] = Field(description="What the person can still fill in; never on the card")
    current_client: str | None = Field(
        default=None,
        description="The client of the one job the person confirmed whose line says Present"
        " (CO-PARSE-02); never guessed",
    )
    employer_of_record: str | None = Field(
        default=None, description="Who pays the person on that job, as they confirmed it"
    )
    tax_type: str | None = Field(default=None, description="W2, C2C or 1099 on that job")


CardField = Literal[
    "name",
    "title",
    "location",
    "rate",
    "work_status",
    "available",
    "notice",
    "skills",
    "highlights",
    "links",
]


class ShareIn(BaseModel):
    """The person is about to copy, print or save their card for this vendor or recruiter."""

    model_config = ConfigDict(extra="forbid")
    grantee: Name = Field(description="Who the card is for, in the person's words")
    how: Literal["copy", "print", "download"]
    fields: Annotated[list[CardField], Field(min_length=1, max_length=10)]
    shows_current_job: bool = Field(
        default=False,
        description="The card also names the current client, employer of record and tax type"
        " (CO-PARSE-02); off unless the person ticks it, as many must not name their client",
    )


class ShareOut(BaseModel):
    id: UUID
    grantee: str
    how: Literal["copy", "print", "download"]
    fields: list[CardField]
    shows_current_job: bool = False
    shared_at: datetime
    withdrawn_at: datetime | None


class ShareListOut(BaseModel):
    items: list[ShareOut] = Field(description="Newest first; withdrawn ones stay, marked")
    still_looking_needed: bool = Field(
        description="14 days with no share and no check-in: answer before sharing again"
    )

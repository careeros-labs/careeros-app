from pydantic import BaseModel, Field

from careeros_api.evidence.schemas import SkillProof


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

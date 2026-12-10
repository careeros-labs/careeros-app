from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ApplyAtSourceOut(BaseModel):
    """The same opening on the employer's own job board, for a job from an agency or a page you
    captured. same_opening: proven (a shared requisition ID, link or posting); possibly_same: the
    same company, title and place, for you to judge."""

    match: Literal["same_opening", "possibly_same"]
    job_id: UUID = Field(description="The employer's own posting")
    title: str
    company: str
    apply_url: str = Field(description="Where to apply on the employer's site")
    evidence: list[str] = Field(description="Why we think so, in plain words")

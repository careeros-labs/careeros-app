from typing import Literal

from pydantic import BaseModel, Field

TrustScoreCode = Literal[
    "posting_signs",
    "sender_checks",
    "sender_login_checks",
    "your_history",
    "h1b_filings",
    "domain_age",
    "e_verify",
]


class TrustScoreInputOut(BaseModel):
    code: TrustScoreCode
    label: str
    known: bool = Field(description="False: we do not have this; it never changes the score")
    value: str = Field(description='Plain words, or "not known"')
    source: str = Field(description="Where the value comes from, or why it is not known")
    points: int = Field(description="Effect on the score: plus raises it, minus lowers it")


class TrustScoreOut(BaseModel):
    """A 0-100 trust score for a job and its sender, with every input shown. Rules only. It starts
    at 50 and each known input adds or removes points; an input we do not have adds nothing.
    null when no input is known. A hint to check, never a verdict."""

    score: int | None = Field(ge=0, le=100)
    note: str
    inputs: list[TrustScoreInputOut]

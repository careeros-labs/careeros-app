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
    """The inputs behind a rough 0-100 estimate for a job and its sender, each with its value,
    source and effect. Rules only. It starts at 50; a warning sign removes points, only your own
    history with the vendor adds points, and an input we do not have adds nothing. Finding no
    warning sign is not proof. A hint to check, never a verdict."""

    rough_estimate: int | None = Field(
        ge=0, le=100, description="Never a headline: our weights are not set yet; null if unknown"
    )
    weights_set: bool = Field(description="False until the owner has chosen the weights")
    note: str
    inputs: list[TrustScoreInputOut]

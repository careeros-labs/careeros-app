from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from careeros_api.channels.plan import CHANNELS, Channel
from careeros_api.insights.schemas import Rate


class PlanIn(BaseModel):
    """A whole split: every channel once, whole percents from 0 to 100 that add up to 100."""

    model_config = ConfigDict(extra="forbid")
    shares: dict[Channel, int]

    @model_validator(mode="after")
    def whole_split(self) -> Self:
        if set(self.shares) != set(CHANNELS):
            raise ValueError(f"name every channel once: {', '.join(CHANNELS)}")
        if any(not 0 <= v <= 100 for v in self.shares.values()):
            raise ValueError("each share is a whole percent from 0 to 100")
        if sum(self.shares.values()) != 100:
            raise ValueError("the shares must add up to 100")
        return self


class PlanOut(BaseModel):
    shares: dict[str, int]
    approved_at: datetime | None = Field(description="null: the default split, never approved")


class ChannelRow(BaseModel):
    channel: Channel
    label: str
    applications: int = Field(description="Sent in the window, counted by the channel of the job")
    answers: int
    rate: Rate


class ChannelsOut(BaseModel):
    """Measured from the person's own applications; the suggestion changes nothing by itself."""

    window_days: int
    rows: list[ChannelRow]
    plan: PlanOut
    suggestion: dict[str, int] | None
    why: list[str]
    history: list[PlanOut] = Field(description="Approved splits, newest first, at most 10")

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Minutes = Literal[15, 30, 60, 120]
MAX_TASKS = 5  # Today's plan is "5 things"


class DayTask(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    done: bool = False


class WeeklyPlanIn(BaseModel):
    """The whole plan; a field left out is cleared. Tasks are for today in your time zone."""

    applications_target: Annotated[int, Field(ge=0, le=100)] | None = None
    messages_target: Annotated[int, Field(ge=0, le=50)] | None = None
    day_minutes: Minutes | None = None
    tasks: Annotated[list[DayTask], Field(max_length=MAX_TASKS)] = []


class FindableIn(BaseModel):
    action: Literal["done", "snooze"] = Field(
        description="done = you refreshed your Dice and LinkedIn profiles; snooze = ask again in "
        "7 days"
    )


class WeekOut(BaseModel):
    week_start: date = Field(description="This week's Monday, in your time zone")
    applications_target: int | None
    messages_target: int | None = Field(description="CareerOS does not count sent messages yet")
    applied: int = Field(description="Applications sent since Monday")
    replies: int = Field(description="Applications that got a first reply since Monday")
    interviews: int = Field(description="Applications that reached an interview since Monday")


class DayOut(BaseModel):
    day: date = Field(description="Today, in your time zone")
    minutes: Minutes | None = Field(description="Your daily time budget")
    tasks: list[DayTask] = Field(description="Today's tasks; empty on a new day")
    applied: int = Field(description="Applications sent today")
    summary: str = Field(description="What got done today, in one plain sentence")


class FindableOut(BaseModel):
    due: bool = Field(description="Never done, or done 14 or more days ago, and not snoozed")
    last_done_at: datetime | None
    snoozed_until: datetime | None


class WeeklyPlanOut(BaseModel):
    time_zone: str
    week: WeekOut
    day: DayOut
    findable: FindableOut
    rejection_line: str = Field(description="A calm line about silence and rejections")
    weekly_summary: str = Field(description="Plain text to copy and share; nothing is sent")

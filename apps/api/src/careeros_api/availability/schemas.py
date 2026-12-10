from datetime import date, time
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def _known_zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Pick a time zone from the list, such as America/Chicago.") from error
    return name


TimeZone = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_known_zone)]


class _Hours(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Wall-clock times in the person's zone, so they carry no offset of their own.
    starts: time
    ends: time

    @model_validator(mode="after")
    def _plain_times_in_order(self) -> Self:
        if self.starts.tzinfo or self.ends.tzinfo:
            raise ValueError("Give times without a zone; the zone is set once for all windows.")
        if self.ends <= self.starts:
            raise ValueError("A window must end after it starts.")
        return self


class WeeklyWindow(_Hours):
    """Every week on this day; 0 is Monday, 6 is Sunday."""

    weekday: Annotated[int, Field(ge=0, le=6)]


class DatedWindow(_Hours):
    """Only on this date."""

    on: date


class Availability(BaseModel):
    """When the person can take calls, in their own time zone. Saving replaces the whole set;
    nothing saved means no times are offered."""

    model_config = ConfigDict(extra="forbid")
    time_zone: TimeZone = "UTC"
    weekly: list[WeeklyWindow] = Field(default_factory=list, max_length=28)
    dates: list[DatedWindow] = Field(default_factory=list, max_length=60)

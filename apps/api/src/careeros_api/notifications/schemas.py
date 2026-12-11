from datetime import datetime
from typing import Self

from pydantic import BaseModel, Field, model_validator


class NotificationOut(BaseModel):
    """One thing that happened to the person or needs them. kind is one of stage_changed,
    reply_received, interview_soon, follow_up_due, run_needs_you, run_submitted, run_failed,
    support_reply, new_matches, mail_needs_you (more may come; a client shows unknown kinds by
    their title and text)."""

    id: str
    kind: str
    title: str
    text: str
    at: datetime
    href: str
    unread: bool


class NotificationsOut(BaseModel):
    """Newest news first (at most 30, from the last 14 days); unread counts the items after the
    person last opened the bell."""

    unread: int
    quiet: bool = Field(
        description="Now is inside the person's quiet hours: nothing counts as new."
    )
    items: list[NotificationOut]


class QuietHours(BaseModel):
    """Local time of day, "HH:MM", in the person's time zone; the window may cross midnight."""

    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def _a_window(self) -> Self:
        if self.start == self.end:
            raise ValueError("start and end must differ")
        return self


class NotificationSettings(BaseModel):
    quiet_hours: QuietHours | None

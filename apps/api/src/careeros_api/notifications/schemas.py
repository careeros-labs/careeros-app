from datetime import datetime

from pydantic import BaseModel


class NotificationOut(BaseModel):
    """One thing that happened to the person or needs them. kind is one of stage_changed,
    reply_received, interview_soon, follow_up_due, run_needs_you, run_submitted, run_failed,
    support_reply (more may come; a client shows unknown kinds by their title and text)."""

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
    items: list[NotificationOut]

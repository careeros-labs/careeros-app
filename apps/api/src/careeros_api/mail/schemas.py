from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MailConnectOut(BaseModel):
    authorization_url: str = Field(description="Open this page (a full-page visit) to ask Google")


class MailCountsOut(BaseModel):
    messages: int = Field(description="Job mails kept (vendor requirements and job alerts)")
    jobs: int = Field(description="Jobs read from this person's mail")


class MailRunOut(BaseModel):
    """How the last mail read went; never any mail content."""

    result: Literal["ok", "skipped", "busy", "error", "reconnect"] = Field(
        description="ok; skipped = some mails could not be read and were left out; busy = Gmail"
        " asked us to slow down, the rest is read later; error = stopped, tried again later;"
        " reconnect = Google refused the connection"
    )
    at: datetime | None = None
    skipped: int = Field(0, description="Mails left out in that run")
    error: str | None = Field(None, description="The kind of error that stopped the run, if any")


class MailPauseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: bool


class MailStatusOut(BaseModel):
    connected: bool
    can_connect: bool = Field(
        description="This server has a Google client and this person may connect Gmail"
    )
    provider: Literal["google"] | None
    address: str | None = Field(description="The connected mailbox")
    scopes: list[str] = Field(description="What Google allowed; gmail.readonly = read only")
    connected_at: datetime | None
    last_sync_at: datetime | None = Field(description="null until mail is read for the first time")
    needs_reconnect: bool = Field(
        description="Google no longer accepts the connection: connect again to keep syncing"
    )
    paused: bool = Field(
        description="The person paused mail reading; nothing is read until resumed"
    )
    last_run: MailRunOut | None
    skip_streak: int = Field(
        description="How many reads in a row left out a mail they could not read; 0 after a clean"
        " read"
    )
    reading_broken: bool = Field(
        description="skip_streak reached the alert threshold: some job mail is not being read"
    )
    counts: MailCountsOut

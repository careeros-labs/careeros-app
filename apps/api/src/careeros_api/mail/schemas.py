from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from careeros_api.applications import ApplicationOut, ApplicationStage
from careeros_api.mail.replies import SimpleReply
from careeros_api.mail.signals import MailCategory, MailDirection

# How long kept job mail stays: until the person deletes it (the default), or a time they chose,
# counted from when CareerOS stored it.
KeepMail = Literal["until_deleted", "90_days", "1_year"]
KEEP_DAYS: dict[KeepMail, int | None] = {"until_deleted": None, "90_days": 90, "1_year": 365}
# How long an automatic reply waits, with Undo, before it is sent (the database's default).
DEFAULT_HOLD_MINUTES = 10


class MailConnectOut(BaseModel):
    authorization_url: str = Field(description="Open this page (a full-page visit) to ask Google")


class MailCategoryCount(BaseModel):
    category: MailCategory
    messages: int


class MailCountsOut(BaseModel):
    messages: int = Field(description="Job mails kept")
    jobs: int = Field(description="Jobs read from this person's mail")
    by_category: list[MailCategoryCount] = Field(
        description="Kept job mails per category; categories with none are left out"
    )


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
    """Change what is given; leave the rest out."""

    model_config = ConfigDict(extra="forbid")
    paused: bool | None = None
    keep_mail: KeepMail | None = Field(None, description="How long kept job mail stays")
    drafts_enabled: bool | None = Field(
        None,
        description="Save reply drafts to Gmail. true needs Google's drafts permission first"
        " (connectGmail with drafts=true): without it 409 mail_scope_missing. false keeps the"
        " permission (Google cannot take back only part of a grant); CareerOS stops using it",
    )
    auto_reply_types: list[SimpleReply] | None = Field(
        None,
        max_length=3,
        description="Automatic simple replies (founders only, 403 not_allowed for others): the"
        " types turned on; [] turns them all off. Turning one on needs Google's send permission"
        " (connectGmail with auto_replies=true), else 409 mail_scope_missing. not_interested is"
        " never on with another type",
    )
    auto_reply_hold_minutes: int | None = Field(
        None, ge=5, le=60, description="How long each automatic reply waits, with Undo, first"
    )

    @model_validator(mode="after")
    def _one_answer(self) -> MailPauseIn:
        types = self.auto_reply_types or []
        if len(set(types)) != len(types):
            raise ValueError("auto_reply_types: each type once")
        if "not_interested" in types and len(types) > 1:
            raise ValueError("auto_reply_types: not_interested is never on with another type")
        return self


class MailOlderOut(BaseModel):
    """Reading the last 12 months of mail, a few hundred mails a run."""

    read: int = Field(description="Mails of the 12-month listing looked at so far")
    total: int = Field(description="Mails in the 12-month listing (at most the newest 20,000)")


class MailAutoRepliesOut(BaseModel):
    allowed: bool = Field(description="This person may use automatic replies (founders only)")
    send_granted: bool = Field(description="Google allowed CareerOS to send (gmail.send)")
    types: list[SimpleReply] = Field(description="The simple reply types turned on")
    hold_minutes: int = Field(description="How long each reply waits, with Undo, before it is sent")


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
    last_checked_at: datetime | None = Field(
        description="When CareerOS last asked Gmail for new mail (a quick check every couple of"
        " minutes, or a sync); null until mail is read for the first time"
    )
    needs_reconnect: bool = Field(
        description="Google no longer accepts the connection: connect again to keep syncing"
    )
    paused: bool = Field(
        description="The person paused mail reading; nothing is read until resumed"
    )
    drafts_enabled: bool = Field(
        description="Save reply drafts to Gmail is on and Google allowed it (gmail.compose)"
    )
    keep_mail: KeepMail = Field(
        description="How long kept job mail stays: until the person deletes it (default), or 90"
        " days or 1 year after CareerOS stored it"
    )
    older_mail: MailOlderOut | None = Field(
        description="Set while older mail is still being read; null when there is none left"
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
    auto_replies: MailAutoRepliesOut


class InterviewProposalOut(BaseModel):
    """An interview time read from the mail. Every text here is the mail's own words: show it as
    plain text; the meeting link is never a clickable link."""

    starts_at: datetime
    ends_at: datetime | None
    time_zone: str = Field(description="The IANA zone the invite was written in")
    title: str | None
    place: str | None
    meeting_link: str | None
    organizer: str | None


class MailSuggestionOut(BaseModel):
    """What a mail suggests; nothing happens until the person confirms it.
    stage: move `application` to proposed_stage (applied: the person wrote about a job they had
    only saved). round: add `interview` to the mail's
    application. link: this mail may be about `application` (two or more matched)."""

    id: UUID
    kind: Literal["stage", "round", "link"]
    application: ApplicationOut | None
    proposed_stage: ApplicationStage | None
    interview: InterviewProposalOut | None


class MailMessageOut(BaseModel):
    """One kept job mail. Subject and sender are the mail's own words: plain text."""

    id: UUID
    received_at: datetime = Field(description="When Gmail got it (sent mail: when it was sent)")
    direction: MailDirection = Field(description="received, or sent by the person")
    from_address: str = Field(description="Who sent it; for sent mail, who it went to")
    last_contact_at: datetime = Field(
        description="The newest kept mail, received or sent, with this same address"
    )
    subject: str
    category: MailCategory
    reason: str | None = Field(description="Why the rules sorted it so, written by CareerOS")
    kind: Literal["vendor_requirement", "job_alert"] | None = Field(
        description="Set when the mail held jobs: a vendor's requirement or a job site's alert"
    )
    sender_warnings: list[str] = Field(description="Signs to check the sender, in plain words")
    document_mention: str | None = Field(
        description="An ID, tax or bank paper the mail names (e.g. passport). CareerOS never"
        " drafts a reply to such mail: the person answers it"
    )
    application: ApplicationOut | None = Field(description="The application this mail is about")
    suggestions: list[MailSuggestionOut] = Field(description="Open suggestions, oldest first")


class MailMessageListOut(BaseModel):
    items: list[MailMessageOut]
    next_cursor: str | None


class MailMessageDetailOut(MailMessageOut):
    body: str = Field(
        description="The mail as plain text (a job alert: its short preview). Untrusted: show it"
        " as text, never as HTML, and never turn its addresses into links"
    )


class MailDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interested: bool = Field(True, description="False: a polite no that shares nothing else")


class MailDraftHint(BaseModel):
    field: Literal["rate"]
    text: str = Field(description="For the person only, e.g. their floor; never in the draft")


class MailDraftOut(BaseModel):
    """A reply to copy; CareerOS never sends it and does not keep it. Plain text."""

    text: str = Field(
        description='Gaps the person must fill read "[please fill: ...]"; nothing is guessed'
    )
    used: list[str] = Field(description="What was filled in from the person's data, in plain words")
    hints: list[MailDraftHint] = Field(
        description="Shown next to the draft to help fill a gap, e.g. the rate floor for the job's"
        " tax term; the draft never states the floor"
    )


class MailGmailDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(
        None,
        min_length=1,
        max_length=5000,
        description="The reply as the person edited it; left out = CareerOS's own draft (as"
        " draftMailReply). Links are taken out",
    )
    interested: bool = Field(True, description="Only when text is left out: as for draftMailReply")


class MailGmailDraftOut(BaseModel):
    """The draft is in the person's Gmail Drafts folder; CareerOS keeps nothing and never sends."""

    draft_id: str = Field(description="Gmail's id of the new draft")
    open_url: str = Field(
        description="Gmail's Drafts folder: the person checks the draft and sends"
    )


class MailOutboxOut(BaseModel):
    """One automatic reply. Subject and address are the mail's own words: plain text."""

    id: UUID
    mail_id: UUID
    reply_type: SimpleReply
    status: Literal["held", "sending", "sent", "undone", "refused"] = Field(
        description="held: waiting, may be undone until send_after; sending; sent; undone by the"
        " person; refused: a rule stopped it (reason)"
    )
    reason: str | None = Field(description="Why it was refused, as a code")
    reason_text: str | None = Field(
        description="Why it was refused, in plain words; for a reply still sending 10 minutes"
        " after it started (the worker stopped mid-send): that it may have been sent"
    )
    to_address: str = Field(description="The sender it answers; never anyone else")
    subject: str
    text: str | None = Field(description="The reply as plain text; null when refused on arrival")
    notice: str | None = Field(
        description="For a sent reply: what was done, as on its application's timeline (\"We"
        " replied to <address> about the <job> role. What we said: <the reply's line>\")"
    )
    created_at: datetime
    send_after: datetime = Field(description="Not sent before this time")
    decided_at: datetime | None
    sent_at: datetime | None


class MailOutboxListOut(BaseModel):
    items: list[MailOutboxOut]
    next_cursor: str | None

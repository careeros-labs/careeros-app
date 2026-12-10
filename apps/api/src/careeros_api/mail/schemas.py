from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.applications import ApplicationOut, ApplicationStage
from careeros_api.jobs.schemas import PayOut, TaxTermsFact, TextFact
from careeros_api.mail.signals import MailCategory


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
    """Either or both; a field left out stays as it is."""

    model_config = ConfigDict(extra="forbid")
    paused: bool | None = None
    auto_move: bool | None = Field(
        None,
        description="Move stages automatically when sure: needs no mailbox to change",
    )


class MailCategoryAccuracy(BaseModel):
    category: MailCategory
    mails: int = Field(description="Test mails of this category")
    caught: int = Field(description="Of those, how many the rules named rightly")
    wrong: int = Field(description="Other test mails the rules wrongly named this category")
    moves_on_its_own: bool = Field(
        description="Enough proof to move a stage on its own: the Wilson 95% lower bound of"
        " named right / named reaches 0.90 for rejection, 0.80 for the others"
    )


class MailAccuracyOut(BaseModel):
    """How the mail rules did on labelled made-up test mail written without reading the rules."""

    mails: int = Field(
        description="Made-up test mails in all, written without reading the rules and never used"
        " to fix them. 0 while that blind set is not written yet: nothing moves on its own"
    )
    categories: list[MailCategoryAccuracy] = Field(
        description="The categories that can move a stage on their own: receipt, interview,"
        " offer, rejection"
    )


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
    auto_move: bool = Field(
        description="Move stages automatically when sure (off by default): a receipt, interview,"
        " offer or rejection in a thread already linked to an application, from a sender with no"
        " warnings, moves it forward with an Undo; anything else stays a suggestion. Only"
        " categories whose accuracy.categories[].moves_on_its_own is true move"
    )
    rejections_to_confirm: int = Field(
        description="How many more rejection suggestions the person must confirm before a"
        " rejection moves on its own (0 when done); undoing an automatic rejection or dismissing"
        " a rejection suggestion starts again"
    )
    rejections_warmup_total: int = Field(
        description="How many rejection suggestions the person confirms in all before a rejection"
        " moves on its own"
    )
    last_run: MailRunOut | None
    counts: MailCountsOut
    unknown_share: float | None = Field(
        ge=0,
        le=1,
        description="Share of kept job mail (0 to 1) the rules could not sort (category unknown;"
        " a job site's alert is sorted by its kind and does not count); null when none is kept",
    )
    accuracy: MailAccuracyOut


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
    stage: move `application` to proposed_stage. round: add `interview` to the mail's
    application. link: this mail may be about `application` (two or more matched)."""

    id: UUID
    kind: Literal["stage", "round", "link"]
    application: ApplicationOut | None
    proposed_stage: ApplicationStage | None
    interview: InterviewProposalOut | None


class MailMoveOut(BaseModel):
    """A stage move CareerOS made from this mail; Undo within 30 days, while it is still the
    application's last move."""

    event_id: UUID
    from_stage: ApplicationStage
    to_stage: ApplicationStage
    at: datetime


DealFactName = Literal["rate", "tax_terms", "end_client", "location", "length", "start", "ask"]


class DealFactOut(BaseModel):
    """One deal fact a mail states, with the mail's own line it came from (no quote, no fact).
    certainty: "sure" only for the person's own records; a fact read from someone else's words is
    "fairly_sure"; a worked-out number is an "estimate" (frontend/design.md rule 10, CO-UX-15)."""

    name: DealFactName
    value: str = Field(description="As the mail says it, cut to 120 characters")
    quote: str = Field(description="The mail's own line, word for word, cut to 200 characters")
    certainty: Literal["sure", "fairly_sure", "estimate"]


class MailUnderstoodOut(BaseModel):
    """What the vendor-mail reader read from a requirement, each fact with the mail's own words
    (quote). Read by rules, not AI; the mail stays untrusted text."""

    tax_terms: TaxTermsFact
    pay: PayOut | None
    end_client: TextFact | None = Field(description="The client the mail names, if any")


class MailMessageOut(BaseModel):
    """One kept job mail. Subject and sender are the mail's own words: plain text."""

    id: UUID
    received_at: datetime = Field(description="When Gmail got it")
    from_address: str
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
    moved: MailMoveOut | None = Field(
        description="The stage move this mail made on its own, while it can still be undone"
    )
    understood: MailUnderstoodOut | None = Field(
        default=None,
        description="A vendor requirement only: its tax terms, pay and client as the reader"
        " saw them",
    )
    from_name: str | None = Field(
        default=None,
        description='The display name in the From line ("Anita Rao"), never guessed; null when'
        " the line has none or the mail was kept before names were saved",
    )
    done_at: datetime | None = Field(
        default=None,
        description="When the person marked it done in CareerOS (hidden from the inbox by"
        " default). Gmail is not changed: the mail stays there",
    )


class MailLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID | None = Field(
        description="One of the person's own applications; null removes the link"
    )


class MailMessageListOut(BaseModel):
    items: list[MailMessageOut]
    next_cursor: str | None


class MailMessageDetailOut(MailMessageOut):
    body: str = Field(
        description="The mail as plain text (a job alert: its short preview). Untrusted: show it"
        " as text, never as HTML, and never turn its addresses into links"
    )
    interview_unclear: str | None = Field(
        None,
        description="An interview mail whose time CareerOS could not read clearly: why, in plain"
        " words. CareerOS never guesses a time, so such a mail proposes no round. Null otherwise",
    )
    deal_facts: list[DealFactOut] = Field(
        default_factory=list,
        description="The deal the mail states (rate, tax terms, end client, location, length,"
        " start, the ask), each with its own line; empty when it states none",
    )


class MailDraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interested: bool = Field(True, description="False: a polite no that shares nothing else")


class MailDraftHint(BaseModel):
    field: Literal["rate"]
    text: str = Field(description="For the person only, e.g. their floor; never in the draft")


class DraftRtrHolder(BaseModel):
    vendor: str
    end_client: str | None
    signed_at: datetime
    sure: bool = Field(description="True: the same job or opening; false: it only looks the same")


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
    # CO-RTR-02: shown before the draft, never in it.
    rtr_holders: list[DraftRtrHolder] = Field(
        default_factory=list,
        description="Active RTRs the person gave for this job or one that looks the same; the mail"
        " may come from one of these vendors, so the person decides",
    )

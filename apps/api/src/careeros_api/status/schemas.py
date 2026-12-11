from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

StatusKind = Literal["ead_end", "opt_end", "stem_opt_end"]
# Stored kinds; the CPT pair is read and written only through /me/status/cpt, never as a clock.
CPT_KINDS = ("cpt_start", "cpt_end")


class StatusDateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ends_on: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    consent: bool = Field(
        description="Must be true: an immigration date is stored only with the person's OK"
    )


class StatusClock(BaseModel):
    id: UUID
    kind: StatusKind
    label: str
    ends_on: date
    days_left: int = Field(description="Days from today (UTC) to the end date; below 0 = passed")
    act: str | None = Field(description="What the person can do now, when a rule says so")
    source: str
    needs_confirm: bool = Field(description="Not confirmed for 90 days: ask the person again")
    confirmed_at: datetime
    version: int
    warning: str | None = Field(
        default=None,
        description="From the rule's warn_at days: the closest mark the date is inside",
    )


class UnemploymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opt_start: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    sevis_days: int | None = Field(
        default=None, ge=0, le=400, description="Days without work as your DSO's SEVIS record says"
    )
    sevis_as_of: date | None = Field(default=None, description="The date that count is from")
    consent: bool

    @model_validator(mode="after")
    def count_with_its_date(self) -> Self:
        if (self.sevis_days is None) != (self.sevis_as_of is None):
            raise ValueError("send sevis_days and sevis_as_of together")
        return self


class UnemploymentOut(BaseModel):
    """Worked out on read. An estimate from the contracts in Money unless a DSO count was typed."""

    id: UUID
    opt_start: date
    days_used: int
    limit: int = Field(description="90 on OPT; 150 in total once a STEM OPT end date is stored")
    days_left: int
    from_sevis: bool
    sevis_days: int | None
    sevis_as_of: date | None
    warning: str | None = Field(description="From 30, 15 and 5 days before the limit")
    note: str
    source: str
    needs_confirm: bool
    confirmed_at: datetime
    version: int


class H1bGraceOut(BaseModel):
    """H-1B grace period after work ends (8 CFR 214.1(l)(2)), worked out on read. An estimate."""

    last_work_day: date
    i94_end: date | None
    ends_on: date = Field(description="The earlier of last work day + 60 days and the I-94 end")
    total_days: int = Field(description="60, or fewer when the I-94 ends sooner")
    days_used: int
    days_left: int
    ended: bool = Field(description="Today is after the end date")
    note: str
    source: str


class StatusVisaGraceOut(H1bGraceOut):
    """TN or E-3 grace period after work ends (60 days, rule in force), worked out on read."""

    kind: Literal["tn", "e3"]
    warning: str | None = Field(description="From the rule's warn_at days; our own reminder")
    source_url: str


class StatusCptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cpt_start: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    cpt_end: date | None = Field(
        default=None, ge=date(2000, 1, 1), le=date(2100, 12, 31), description="None = still going"
    )
    consent: bool = Field(description="Must be true: an immigration date is stored only with OK")

    @model_validator(mode="after")
    def end_not_before_start(self) -> Self:
        if self.cpt_end is not None and self.cpt_end < self.cpt_start:
            raise ValueError("cpt_end is before cpt_start")
        return self


class StatusCptOut(BaseModel):
    """Months of full-time CPT, worked out on read. 12 months or more ends OPT eligibility."""

    cpt_start: date
    cpt_end: date | None
    months_used: int
    limit_months: int
    reaches_limit_on: date = Field(description="The start date plus the limit in months")
    over_limit: bool
    days_left: int | None = Field(description="To the limit while CPT runs; none once it stopped")
    warning: str | None = Field(description="From the rule's warn_at days; our own reminder")
    eligibility_note: str | None = Field(description="Set once the limit is reached")
    source: str
    source_url: str


class StatusRuleNotice(BaseModel):
    """A rule that would change a number but is not in force: an info card, never a number."""

    id: str
    state: Literal["proposed", "final_not_in_force", "court_blocked"]
    published: date = Field(description="When it was published or blocked")
    note: str
    source: str
    source_url: str
    checked_on: date | None = Field(
        description="The day a person read that page; null = not checked"
    )


class StatusDeadlineOffer(BaseModel):
    """The person's shortest clock is shorter than a typical search: deadline mode is worth
    offering. Only an offer; the person decides."""

    label: str = Field(description="The clock that is shortest")
    days_left: int
    typical_days: int
    as_of: str
    source: str
    source_url: str


class StatusReportingReminder(BaseModel):
    """A new job on STEM OPT starts a short window to tell the school's DSO. An estimate."""

    start_date: date
    due_on: date
    days_left: int = Field(description="Below 0 once the window has passed")
    label: str
    act: str
    source: str
    source_url: str


class StatusOut(BaseModel):
    """Worked out on read from the person's own dates; nothing here is stored."""

    clocks: list[StatusClock] = Field(description="Soonest end first")
    checked: date = Field(description="When the rules behind these clocks were last checked")
    rules_may_have_changed: bool = Field(description="The rules were checked over 90 days ago")
    note: str
    unemployment: UnemploymentOut | None = None
    rule_notices: list[StatusRuleNotice] = Field(
        default_factory=list, description="Dated cards for rules not in force; they change no clock"
    )
    reporting: list[StatusReportingReminder] = Field(
        default_factory=list, description="Only on STEM OPT: one per job that started lately"
    )
    deadline_offer: StatusDeadlineOffer | None = Field(
        default=None, description="Set when a clock ends before a typical search would"
    )
    h1b_grace: H1bGraceOut | None = Field(
        default=None, description="Only for an H-1B work status with a last work day saved"
    )
    visa_grace: StatusVisaGraceOut | None = Field(
        default=None, description="Only for a TN or E-3 work status with a last work day saved"
    )
    cpt: StatusCptOut | None = Field(default=None, description="Only once CPT dates are saved")
    work_status_needs_confirm: bool = Field(
        default=False,
        description="A rule that touches your work status changed state after you last saved or"
        " confirmed it: ask again. Fillers and matching keep using the status meanwhile",
    )
    work_status_rule_changed_on: date | None = Field(
        default=None, description="The date of that change; set only with work_status_needs_confirm"
    )

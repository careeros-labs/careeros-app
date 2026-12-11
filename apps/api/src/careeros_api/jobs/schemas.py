from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import IntEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from careeros_api.applications import MyApplication
from careeros_api.apply_source.schemas import ApplyAtSourceOut
from careeros_api.matching.fit import Fact as FitFact


@dataclass(frozen=True)
class Pay:
    """Pay exactly as the source gave it. period is hour/day/week/month/year or unknown."""

    min: Decimal | None
    max: Decimal | None
    currency: str | None
    period: str
    raw_text: str


@dataclass(frozen=True)
class RawJob:
    """One posting as a board reader found it, before any of our rules run."""

    source_job_id: str
    title: str
    url: str
    text: str
    apply_url: str | None = None
    locations: tuple[str, ...] = ()
    workplace: str | None = None
    workplace_quote: str | None = None  # the source's own words; None when it only gave a flag
    employment: str | None = None
    pay: Pay | None = None
    posted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    # The employer a feed of many companies names; None means the board's own company.
    company: str | None = None


# What the API sends. An unknown fact has value null: never a guess.

Workplace = Literal["remote", "hybrid", "onsite"]
EmploymentType = Literal[
    "full_time", "part_time", "contract", "contract_to_hire", "temporary", "internship"
]
# From the title only; null when the title names no level.
Level = Literal[
    "internship",
    "entry_level",
    "junior",
    "mid_level",
    "senior",
    "staff",
    "principal",
    "lead",
    "architect",
    "manager",
    "director",
    "executive",
]
TaxTerm = Literal["w2", "c2c", "1099", "w2_only", "no_c2c", "corp_to_corp_ok"]
PayPeriod = Literal["hour", "day", "week", "month", "year", "unknown"]
CompanyKind = Literal[
    "employer", "staffing_agency", "prime_vendor", "implementation_partner", "consulting", "unknown"
]
JobEducation = Literal["high_school", "associate", "bachelor", "master", "doctorate"]
# A city, state or country typed in a filter: letters, digits, spaces, dots, apostrophes, hyphens.
PLACE_PART = r"^[\w .'\u2019-]+$"
FactSource = Literal["source_field", "rules", "ai", "user"]
Citizenship = Literal[
    "usc", "usc_gc", "us_person"
]  # us_person: citizen, green card, refugee, asylee
Sponsorship = Literal["offered", "not_offered", "unclear"]  # unclear: the posting says both
Clearance = Literal["required", "preferred"]
QualityCode = Literal[
    "asks_fee",
    "equipment_cheque",
    "chat_app",
    "text_interview",
    "asks_ssn_or_bank",
    "high_pay_easy_work",
    "crypto_or_gift_cards",
    "early_id_request",
    "sender_mismatch",
    "ghost_evergreen",
    "long_unpaid_task",
    "you_pay_costs",
    "many_assessments",
    "long_application",
]


class PostedWithin(IntEnum):
    """Days. An enum (not Literal) so the query string "3" is read as the number 3."""

    day = 1
    three_days = 3
    week = 7
    two_weeks = 14


class Fact(BaseModel):
    quote: str | None = None
    source: FactSource | None = None
    confidence: float | None = None


class TextFact(Fact):
    value: str | None = None


class EmploymentFact(Fact):
    value: list[EmploymentType] | None = None


class LevelFact(Fact):
    value: Level | None = None


class TaxTermsFact(Fact):
    value: list[TaxTerm] | None = None


class CitizenshipFact(Fact):
    value: Citizenship | None = None


class SponsorshipFact(Fact):
    value: Sponsorship | None = None


class ClearanceFact(Fact):
    value: Clearance | None = None


class ExportControlFact(Fact):
    value: Literal["mentioned"] | None = None


class WorkAuthorizationOut(BaseModel):
    """What the posting says about who may be hired. null = the posting does not say."""

    citizenship: CitizenshipFact
    sponsorship: SponsorshipFact
    clearance: ClearanceFact
    export_control: ExportControlFact
    note: str = "General information from the posting text, not legal advice."


class PostingVacancyFact(Fact):
    value: Literal["current", "pipeline_only"] | None = None


class PostingAiUseFact(Fact):
    value: Literal["disclosed"] | None = None


class PostingNoticesOut(BaseModel):
    """What the posting says about the opening itself (Ontario 2026 job-posting rules). null = the
    posting does not say."""

    vacancy_status: PostingVacancyFact
    expected_hire_by: TextFact = Field(description="ISO date: the closing or hire-by date")
    ai_used_disclosed: PostingAiUseFact = Field(description="quote = the posting's AI notice")
    jurisdiction: TextFact = Field(description="Where the posting rules come from")


class Money(BaseModel):
    amount: str
    currency: str
    period: PayPeriod


class PayOut(BaseModel):
    min: Money | None
    max: Money | None
    quote: str | None


class CompanyOut(BaseModel):
    id: UUID
    name: str
    kind: CompanyKind  # who posted this job: the employer itself, or an agency or consulting firm
    kind_quote: str | None  # the proof: the company name on a list, or the posting's sentence


class QualityFlagOut(BaseModel):
    """A warning sign. high: a scam sign. check: look first; never a reason to hide the job."""

    code: QualityCode
    level: Literal["high", "check"]
    reason: str  # one plain sentence
    quote: str  # the posting's exact words (at most 120 characters), or the apply link


QualityPart = Literal[
    "days_open",
    "reposts",
    "always_open",
    "scam_signs",
    "check_signs",
    "pay",
    "place",
    "poster",
    "copies",
    "description",
]


class QualityPartOut(BaseModel):
    code: QualityPart
    points: int  # 0 for a good fact, below 0 for a bad one
    reason: str  # one plain fact, e.g. "Open 41 days"; the UI shows this, never the points


class JobQualityOut(BaseModel):
    """Rules only, computed on read (CO-ING-06). The score is for ranking, not for showing."""

    score: int = Field(ge=0, le=100)
    parts: list[QualityPartOut]


class FitReason(BaseModel):
    fact: FitFact
    status: Literal["match", "miss", "check"]
    text: str


class FitPartOut(BaseModel):
    """One part's share of the score: points earned of its max. Points add up to the score and
    maxes to 100; "cap" is the points a blocker took away (below 0, max 0)."""

    name: Literal[FitFact, "cap"]
    points: int
    max: int
    status: Literal["match", "miss", "check"]


class FitOut(BaseModel):
    score: int
    label: Literal["excellent", "good", "fair", "low"]
    reasons: list[FitReason]
    parts: list[FitPartOut] = []


class OpenToYouOut(BaseModel):
    """Can YOU take this job, from your saved work status and the posting's own words (the same
    rules as the fit's eligibility part; general information, never legal advice). Absent when you
    have not saved a work status."""

    state: Literal["open", "check", "not_open"]
    reason: str  # plain words
    quote: str | None  # the posting's sentence behind the reason, when it has one
    # CO-LEGAL-03: the rule behind the answer, its official page, the date the rules were written
    # from it (the page was not re-read then), and that this is not legal advice.
    rule: str
    rule_link: str | None  # none when CareerOS has no rule for the status
    as_of: date
    note: str


class RequisitionOut(BaseModel):
    """The real opening this posting is a copy of. Copies join only on proof: the same
    requisition id for the same employer, the same link, or the same ATS posting."""

    id: UUID
    copies: int  # open postings of this opening, this one included
    first_seen_at: datetime  # when we first saw any copy
    repost_count: int  # times it came back after every copy had closed


PassReason = Literal[
    "not_my_field",
    "too_junior",
    "too_senior",
    "wrong_place",
    "pay_too_low",
    "no_c2c",
    "bad_company",
    "other",
]
MAX_PASS_NOTE = 200


class PassIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: PassReason | None = None
    note: str | None = Field(default=None, max_length=MAX_PASS_NOTE)


class PassedOut(BaseModel):
    """You said this job is not for you. Search and Today hide it from you until you undo."""

    reason: PassReason | None
    note: str | None
    at: datetime


class FromMailOut(BaseModel):
    """A private job read from the person's own job mail (a vendor requirement or a board alert)."""

    vendors: int = Field(description="How many vendors sent this requirement (0 for alert mail)")
    vendor_names: list[str] = Field(description="The vendors' names as their mail gave them")
    first_arrived_at: datetime = Field(description="When the first of these mails arrived")
    alert_only: bool = Field(
        description="Only from board alert mail: title, company, place and link, nothing more"
    )
    page: Literal["read", "not_readable"] | None = Field(
        default=None,
        description="An alert job's own board page: read (its text and facts are in), or"
        " not_readable (gone, blocked or not a job page; not tried again). Null until then",
    )


SAME_OPENING_CAP = 20


class OpeningCopyOut(BaseModel):
    """Another copy of the same opening that you may see, with what it states. Unknown is null."""

    job_id: UUID
    match: Literal["req", "likely"] = Field(
        description="req: the same requisition or the same Req ID for the end client (proof);"
        " likely: only the same title, named end client and duration (a guess, show it as one)"
    )
    source_kind: Literal["vendor_mail", "job_board", "company_site"]
    poster: str | None = Field(description="The vendor's name as its mail gave it, or the company")
    pay: PayOut | None  # as stated: never converted between hourly and yearly
    tax_terms: list[TaxTerm]
    first_seen_at: datetime  # when its mail arrived, or when we first saw the posting


class JobCard(BaseModel):
    id: UUID
    title: str
    company: CompanyOut | None
    # A captured job's company as the page named it, unchecked; company stays null for it.
    company_as_given: TextFact
    locations: list[str]  # the source's own words
    workplace: Workplace | None
    workplace_quote: str | None  # the posting's words for it; None when the board gave a flag
    employment_type: EmploymentFact
    tax_terms: TaxTermsFact
    level: LevelFact
    pay: PayOut | None
    end_client: TextFact
    end_client_unknown: bool = Field(
        False,
        description="A staffing or vendor posting that names no end client: ask before any RTR"
        " (CO-RTR-03). False for an employer's own posting",
    )
    posted_at: datetime | None
    first_seen_at: datetime
    # The last time a read saw the posting still open; None for rows built without it.
    last_checked_at: datetime | None = None
    unchecked_since: datetime | None = Field(
        default=None,
        description="Set when the job's board is paused, so nobody checks it any more: when it was"
        " last seen open. Show 'Not checked since <date>: its board is paused'. It is not closed.",
    )
    fit: FitOut | None  # null when open_to_you is not_open: no score for a job you cannot take
    open_to_you: OpenToYouOut | None = None  # null when you have not saved a work status
    closed: bool
    my_application: MyApplication | None
    apply_url: str | None
    quality_flags: list[QualityFlagOut]  # high first; empty when there are none
    requisition: RequisitionOut | None = None  # None for a private job
    passed: PassedOut | None = None  # only ever your own pass
    quality: JobQualityOut | None = None
    from_mail: FromMailOut | None = None  # None unless the job came from the person's mail
    via: str | None = Field(
        default=None,
        description="A board whose terms ask us to name it as the source (e.g. Remote OK);"
        " show it next to the posted line",
    )
    watching: list[str] = Field(
        default=[],
        description="Your watched companies and skills this job matches (search and job detail)",
    )
    resume_closeness: float | None = Field(
        default=None,
        ge=-1,
        le=1,
        description="How close the job's text is in meaning to your newest resume: the cosine"
        " similarity of the two vectors from the model on CareerOS's own server, to 3 decimals"
        " (real jobs fall about 0.4 to 0.9). Only for ordering jobs against each other: not a"
        " percentage, not a chance of an interview and not the fit score. Set only in"
        " searchJobs with sort=match, for a job that has a vector; null everywhere else (other"
        " sorts, job detail, Today).",
    )


class SourceOut(BaseModel):
    name: str
    url: str


class ActivityOut(BaseModel):
    days_open: int


class SponsorYearOut(BaseModel):
    fiscal_year: int
    filings: int = Field(description="H-1B LCAs decided that fiscal year")
    certified: int
    new_positions: int = Field(
        description="Positions requested for workers new to this employer, on certified filings"
        " (requested, not people hired)"
    )


class SponsorHistoryOut(BaseModel):
    """The employer's H-1B wage filings, newest fiscal year first. Information with its source
    and date; never a grade and never a promise."""

    legal_name: str = Field(description="The employer's name as filed, matched to the job by name")
    years: list[SponsorYearOut]
    source: str
    files: str = Field(description="The newest year's quarter files")
    as_of: date = Field(description="The newest decision in those files")
    note: str


class SkillAsked(BaseModel):
    name: str
    quote: str  # the posting's sentence that asks for it (at most 120 characters)
    have: bool  # in your profile skills (also by another name: Postgres = PostgreSQL)


class JobSkillsOut(BaseModel):
    """Skills from the skills dictionary and your own skills that the posting names. Required
    unless the posting puts them under a nice-to-have heading or says "is a plus"."""

    required: list[SkillAsked]
    nice_to_have: list[SkillAsked]
    summary: str  # "You match 6 of 8 required skills and 2 of 5 nice-to-have."


class JobDetail(JobCard):
    description: str
    source: SourceOut
    activity: ActivityOut
    work_authorization: WorkAuthorizationOut
    posting_notices: PostingNoticesOut | None = None
    sponsor_history: SponsorHistoryOut | None = Field(
        default=None,
        description="The employer's H-1B filings (DOL LCA data) in the 3 newest loaded fiscal"
        " years, 0 for a loaded year without filings; null when none were found. Sent to everyone;"
        " the web shows it only to people whose work status needs sponsorship.",
    )
    apply_at_source: ApplyAtSourceOut | None = Field(
        default=None,
        description="For a job from an agency or a captured page: the same opening on the"
        " employer's own board, with the evidence; null when none is found",
    )
    skills: JobSkillsOut
    same_opening: list[OpeningCopyOut] = Field(
        default=[],
        description="Other copies of this opening (other vendors' mail, the company's own posting),"
        f" newest first, at most {SAME_OPENING_CAP}. Copies join on a requisition id for the end"
        " client, a board's proof, or (mail only, match likely) the same title, named end client"
        " and duration in months.",
    )


# Search counts stop here: counting every match of a broad search takes seconds at a million jobs.
COUNT_CAP = 1000

# "last_visit": only jobs first seen after the person last looked at the jobs list.
Since = Literal["last_visit"]


class JobsVisitOut(BaseModel):
    since: datetime | None = Field(
        description="When you last looked at the jobs list before this visit; jobs first seen"
        " later are new. Null on a first visit."
    )
    count: int = Field(
        description="Open jobs first seen after `since` (passed jobs left out), counted up to"
        f" {COUNT_CAP:,}: {COUNT_CAP:,} means that many or more."
    )


class JobSearchOut(BaseModel):
    items: list[JobCard]
    next_cursor: str | None
    approx_total: int = Field(
        description=f"Jobs that match, counted up to {COUNT_CAP:,}: {COUNT_CAP:,} means that many"
        " or more."
    )
    hidden_applied: int = Field(
        default=0,
        description="With hide_applied, on the first page: matching jobs it hid (you applied, or"
        f" were not selected), counted among the newest {COUNT_CAP:,} (a lower bound when"
        " approx_total is that large). 0 without hide_applied.",
    )
    hidden_not_open: int = Field(
        default=0,
        description="With hide_not_open: jobs left out because they are not open to your work"
        f" status, found among the newest {COUNT_CAP:,} matches only (a lower bound). 0 otherwise.",
    )
    hidden_below_floor: int = Field(
        default=0,
        description="With min_rate: jobs the other filters keep that min_rate hides because their"
        f" stated pay is below it, counted among the newest {COUNT_CAP:,} jobs that match (a lower"
        " bound when approx_total is that large). 0 without min_rate.",
    )


class PassedJobsOut(BaseModel):
    items: list[JobCard]  # the latest pass first
    next_cursor: str | None


# Capture: everything here came from a page the person was reading, so all of it is untrusted.
SHORT_FIELD = 10_000  # a generous request limit; we keep at most a few hundred characters
MAX_URL = 2048
MAX_PASTED_TEXT = 200_000


class CapturedPostingIn(BaseModel):
    """The page's JobPosting fields (schema.org JSON-LD) as the browser extension read them."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=SHORT_FIELD)
    company: str | None = Field(default=None, max_length=SHORT_FIELD)
    location: str | None = Field(default=None, max_length=SHORT_FIELD)
    employment_type: str | None = Field(default=None, max_length=SHORT_FIELD)
    pay_text: str | None = Field(default=None, max_length=SHORT_FIELD)
    date_posted: str | None = Field(default=None, max_length=SHORT_FIELD)
    apply_url: str | None = Field(default=None, max_length=SHORT_FIELD)
    description: str | None = Field(default=None, max_length=2_000_000, description="HTML or text")


class JobCaptureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=MAX_URL, description="The page's address, http or https")
    posting: CapturedPostingIn | None = None
    text: str | None = Field(
        default=None, max_length=MAX_PASTED_TEXT, description="Job text the person pasted"
    )


# The on/off chips, named as searchJobs' own query parameters.
Chip = Literal[
    "sponsors_visa",
    "no_citizenship_required",
    "hide_staffing",
    "hide_ghost",
    "hide_applied",
    "new_grad",
    "opt_cpt_ok",
    "nonprofit",
]


class ChipCountOut(BaseModel):
    chip: Chip
    count: int = Field(description=f"Jobs listed with this chip on too, up to {COUNT_CAP:,}")
    at_least: bool = Field(description=f"The count stopped at {COUNT_CAP:,}: there may be more")


class JobChipCountsOut(BaseModel):
    """CO-SRCH-02 live counts for the current search, one per on/off chip."""

    chips: list[ChipCountOut]
    note: str

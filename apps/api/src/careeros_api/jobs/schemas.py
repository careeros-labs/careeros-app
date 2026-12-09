from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import IntEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from careeros_api.applications import MyApplication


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


# What the API sends. An unknown fact has value null: never a guess.

Workplace = Literal["remote", "hybrid", "onsite"]
EmploymentType = Literal[
    "full_time", "part_time", "contract", "contract_to_hire", "temporary", "internship"
]
TaxTerm = Literal["w2", "c2c", "1099", "w2_only", "no_c2c", "corp_to_corp_ok"]
PayPeriod = Literal["hour", "day", "week", "month", "year", "unknown"]
CompanyKind = Literal[
    "employer", "staffing_agency", "prime_vendor", "implementation_partner", "consulting", "unknown"
]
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


class FitReason(BaseModel):
    fact: str  # which part: title, skills, employment_type, tax_terms, workplace, pay, eligibility
    status: Literal["match", "miss", "check"]
    text: str


class FitOut(BaseModel):
    score: int
    label: Literal["excellent", "good", "fair", "low"]
    reasons: list[FitReason]


class JobCard(BaseModel):
    id: UUID
    title: str
    company: CompanyOut | None
    locations: list[str]  # the source's own words
    workplace: Workplace | None
    workplace_quote: str | None  # the posting's words for it; None when the board gave a flag
    employment_type: EmploymentFact
    tax_terms: TaxTermsFact
    pay: PayOut | None
    end_client: TextFact
    posted_at: datetime | None
    first_seen_at: datetime
    fit: FitOut | None
    closed: bool
    my_application: MyApplication | None
    apply_url: str | None
    quality_flags: list[QualityFlagOut]  # high first; empty when there are none


class SourceOut(BaseModel):
    name: str
    url: str


class ActivityOut(BaseModel):
    days_open: int


class JobDetail(JobCard):
    description: str
    source: SourceOut
    activity: ActivityOut
    work_authorization: WorkAuthorizationOut


class JobSearchOut(BaseModel):
    items: list[JobCard]
    next_cursor: str | None
    approx_total: int

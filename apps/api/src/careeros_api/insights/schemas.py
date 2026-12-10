from datetime import date, datetime
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field

from careeros_api.applications import ApplicationStage
from careeros_api.jobs.schemas import Money
from careeros_api.profile.schemas import FloorTaxTerm, RateFloor


class Period(IntEnum):
    """Days. An enum (not Literal) so the query string "30" is read as the number 30."""

    week = 7
    month = 30
    quarter = 90


class Rate(BaseModel):
    """numerator of denominator, shown by one small-number rule: under 5 only "x of n"; 5 to 29
    "x of n" with the 95% Wilson range; 30 or more the percent with the range. rate is null below
    30 (enough_data false); the range is null below 5. maturity is final once every counted
    application is old enough for most answers to have come (30 days; offers 60)."""

    numerator: int
    denominator: int
    rate: float | None
    wilson_low: float | None
    wilson_high: float | None
    enough_data: bool
    maturity: Literal["final", "still_open"]
    text: str


class StageCount(BaseModel):
    stage: ApplicationStage
    count: int


class ReplyByDay(BaseModel):
    """Of the applications sent at least `day` days ago, how many had a reply within `day` days."""

    day: int
    rate: Rate


class Breakdown(BaseModel):
    key: str
    applied: int
    applied_to_reply: Rate
    applied_to_interview: Rate


class WeekCount(BaseModel):
    """Applications sent in the week (Monday to Sunday, UTC) that starts on week_start."""

    week_start: date
    applied: int


class InsightsOut(BaseModel):
    days: int
    since: datetime
    saved: int
    applied: int
    stages: list[StageCount]
    applied_to_reply: Rate
    applied_to_interview: Rate
    interview_to_offer: Rate
    replied_by_day: list[ReplyByDay]
    median_days_to_first_reply: float | None
    timed_replies: int
    by_source: list[Breakdown]
    by_tax_term: list[Breakdown]
    by_poster_kind: list[Breakdown]
    weekly: list[WeekCount]


WhatIfKey = Literal["hybrid", "any_job_type", "any_tax_term", "any_level", "lower_pay"]


class WhatIfChange(BaseModel):
    key: WhatIfKey
    text: str
    more: int  # strong matches this change would add
    examples: list[str]  # up to 3 job titles, best fit first


class WhatIfOut(BaseModel):
    """Strong matches (excellent or good fit) among the jobs first seen in the last `days`, and
    how many more each change to the default profile's preferences would bring. Nothing is saved.
    A change shows only when it would loosen something the person set."""

    days: int
    matches: int
    changes: list[WhatIfChange]


class SkillReturnTerm(BaseModel):
    """Hourly USD rates of the jobs that state this tax term (a job stating two counts in both)."""

    tax_term: FloorTaxTerm
    hourly: int
    median_hourly: Money | None = Field(description="Middle of those rates; null under 30")
    your_floor: RateFloor | None = Field(description="Your hourly USD floor for this term")


class SkillReturnOut(BaseModel):
    """Among the jobs first seen in the last `days` (the `looked_at` closest to your titles), how
    many more would be strong matches (excellent or good fit) if your profile had this skill with a
    proven story. Past postings, not a promise. Nothing is saved. Rates are split by tax term,
    never mixed; a median only from 30 rates of one term, below that only the counts."""

    skill: str = Field(description="As the skills dictionary writes it")
    days: int
    looked_at: int
    capped: bool = Field(description="looked_at reached the limit: the jobs closest to your titles")
    already_proven: bool = Field(description="A confirmed story already shows it; more is 0")
    listed: bool = Field(description="Already in your skills: these jobs already count it")
    more: int
    examples: list[str] = Field(description="Up to 3 job titles, best fit first")
    with_pay: int = Field(description="Of the `more` jobs, how many state any pay")
    hourly: int = Field(description="Of the `more` jobs, how many state an hourly USD rate")
    by_term: list[SkillReturnTerm] = Field(description="Only terms with a rate, in term order")
    unstated: int = Field(description="Hourly USD rates of jobs that state no tax term")


SignalName = Literal["fit", "sponsorship", "poster"]


class SignalGroup(BaseModel):
    value: str
    label: str
    sent: int
    reply: Rate
    interview: Rate
    offer: Rate


class SignalRow(BaseModel):
    signal: SignalName
    title: str
    groups: list[SignalGroup] = Field(description="Most applications first")


class SignalOutcomesOut(BaseModel):
    """Applications sent in the last `days`, grouped by each signal their job showed, with what
    followed. Read only."""

    days: int
    applications: int
    signals: list[SignalRow]
    note: str

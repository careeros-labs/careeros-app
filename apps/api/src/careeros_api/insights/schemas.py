from datetime import date, datetime
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field

from careeros_api.applications import ApplicationStage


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


class MetricDefOut(BaseModel):
    """One written definition: what a number means and exactly how it is counted."""

    key: str
    name: str
    definition: str
    numerator: str
    denominator: str
    window: str
    small_number_rule: str


class MetricDictionaryOut(BaseModel):
    metrics: list[MetricDefOut]


class WeekInterviews(BaseModel):
    """Applications whose first interview step was in the week (Monday to Sunday, UTC)."""

    week_start: date
    interviews: int


class ResumeGroup(BaseModel):
    """Applications sent with one resume file, or "not recorded". key is the resume's id (two files
    may share a name); label is the file name, with the day it was added when names clash."""

    key: str
    label: str
    applied: int
    applied_to_reply: Rate
    applied_to_positive: Rate
    applied_to_interview: Rate


class SpeedBucket(BaseModel):
    key: Literal["same_day", "days_1_3", "days_4_7", "longer", "no_reply"]
    label: str
    count: int
    share: float | None = Field(description="Only from 30 counted applications; else null")


class VendorSpeed(BaseModel):
    """How fast one vendor answers, by calendar days from sending to the first reply. Counts only
    under 30 applications. still_waiting: no reply yet and under 30 days old (not counted in the
    buckets). A reply with no known time is left out."""

    vendor: str
    applications: int
    buckets: list[SpeedBucket]
    still_waiting: int


class MetricsOut(BaseModel):
    """The tracker numbers beyond /insights, each named by its key in the metric dictionary."""

    days: int
    since: datetime
    applied: int
    positive_response: Rate
    screen: Rate
    interviews_per_week: list[WeekInterviews]
    by_resume: list[ResumeGroup]
    vendor_reply_speed: list[VendorSpeed]


class CompareSide(BaseModel):
    key: str = Field(description='A source name, or a resume\'s id (or "not recorded")')
    label: str = Field(description="What to show: the source name, or the resume file name")
    applied: int
    reply: Rate


class CompareOut(BaseModel):
    """Two sources, or two resumes, side by side on the reply rate. Each side needs 20 applications.
    p_a_better is the chance A's true reply rate is higher, from a Beta(1+replies, 1+silent) model
    of each side; a winner is named only at 0.9 or more (0.1 or less for B). Only applications sent
    30 or more days ago count, on both sides, so a side with many new applications is not
    penalised for answers still to come."""

    by: Literal["source", "resume"]
    days: int
    a: CompareSide
    b: CompareSide
    p_a_better: float | None = Field(description="Null until both sides have 20 applications")
    verdict: Literal["a_better", "b_better", "no_clear_winner", "not_enough_data"]


class ChannelShare(BaseModel):
    channel: str
    label: str
    share: Rate = Field(description="Applications through this channel of all applications sent")


class PredictorsOut(BaseModel):
    """What the person's own search looks like on the things linked to getting hired. They describe
    the search; none of them proves it causes a hire. A channel mix share follows the small-number
    rule; the per-week lists are counts. days_since_last_interview is null with no interview in
    the period; former-employer and referral shares wait for those channels to be recorded."""

    days: int
    applied: int
    interviews_per_week: list[WeekInterviews]
    applications_per_week: list[WeekCount]
    channel_mix: list[ChannelShare]
    role_breadth: int = Field(description="Distinct job titles among the applications sent")
    days_since_last_interview: int | None
    note: str


class RankingQualityOut(BaseModel):
    """CO-EVAL-03, read only: of the jobs shown to you in a top 25 in the last `days`, the share
    you saved or applied to, weighted for how likely each place was seen. Null below `needed`."""

    days: int
    shown: int  # different jobs shown in a top 25
    saved_or_applied: int  # of those, saved or applied to after they were shown
    needed: int  # shown jobs needed before a share is given
    enough_data: bool
    precision_at_25: float | None
    text: str

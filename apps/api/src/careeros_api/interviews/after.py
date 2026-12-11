"""After a round: a thank-you note right after it, then at most two follow-ups (CO-INT-08).

Worked out on each request from the person's own debrief; nothing is scheduled, and nothing is
sent: the person sends every note themselves. Weekends are skipped; holidays are not.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from careeros_api.applications import ApplicationJobOut
from careeros_api.interviews.review import ASK_FOR, end_of
from careeros_api.interviews.schemas import NudgeKind, RoundDraft, RoundOut
from careeros_api.notify.messages import render

WAIT = 5  # business days: after the round, and between two follow-ups
AFTER_DATE_GIVEN = 1  # business days after the date the recruiter gave
MAX_FOLLOW_UPS = 2


@dataclass(frozen=True)
class Nudge:
    kind: NudgeKind
    due_on: date


def add_business_days(day: date, days: int) -> date:
    while days > 0:
        day += timedelta(days=1)
        days -= day.weekday() < 5
    return day


def nudges(one: RoundOut, now: datetime) -> list[Nudge]:
    """What to send now. Nothing once the round has a result: an answer came. The thank-you goes
    away after a week; the follow-up stays due until it is sent."""
    end = end_of(one)
    if one.outcome != "pending" or end > now:
        return []
    debrief = one.debrief
    found = []
    day = end.astimezone(UTC).date()
    if not (debrief and debrief.thank_you_sent) and now < end + ASK_FOR:
        found.append(Nudge("thank_you", day))
    sent = debrief.follow_ups_sent if debrief else []
    if len(sent) < MAX_FOLLOW_UPS:
        if sent:
            due = add_business_days(max(sent), WAIT)
        elif debrief and debrief.reply_by:
            due = add_business_days(debrief.reply_by, AFTER_DATE_GIVEN)
        else:
            due = add_business_days(day, WAIT)
        if due <= now.astimezone(UTC).date():
            found.append(Nudge("follow_up", due))
    return found


def _greet(interviewer: str | None, with_whom: str | None) -> str | None:
    """The interviewer the person wrote down (without a bracket or contact part), else the first
    name of `with_whom`: "Sam Lee (Example Staffing)" greets "Sam", never the firm."""
    for text, first_only in ((interviewer, False), (with_whom, True)):
        name = re.split(r"[(,]", text or "")[0].strip()
        if name:
            return name.split()[0] if first_only else name
    return None


def draft(one: RoundOut, job: ApplicationJobOut, nudge: Nudge) -> RoundDraft:
    """Only what the person wrote down: their interviewer, the job, the topic."""
    debrief = one.debrief
    name = _greet(debrief.interviewer if debrief else None, one.with_whom)
    topic = debrief.topic if debrief else None
    said = render(
        "ROUND_THANK_YOU" if nudge.kind == "thank_you" else "ROUND_FOLLOW_UP",
        greeting=f"Hello {name}," if name else "Hello,",
        role=job.title,
        company=job.company_name or "your company",
        topic_line=f" We talked about {topic}." if topic else "",
    )
    return RoundDraft(subject=said.subject, body=said.body, due_on=nudge.due_on)

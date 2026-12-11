"""After a round: ask for its questions 2 hours after it ends, and bring back the questions that
felt weak 1, 3, 7 and 14 days after it (the old app's review days, careeros/interviews/coach.py).
Worked out on each request from the person's own debriefs; nothing is scheduled or stored apart.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from careeros_api.interviews.schemas import REVIEW_DAYS, InterviewOut, QuestionReview, RoundOut

ASK_AFTER = timedelta(hours=2)
ASK_FOR = timedelta(days=7)  # after a week without a list, the reminder goes away


def end_of(one: RoundOut) -> datetime:
    return one.ends_at or one.starts_at + timedelta(hours=1)  # no end = one hour, as elsewhere


def asks_for_questions(one: RoundOut, now: datetime) -> bool:
    """Ended 2 hours to 7 days ago, and no questions written down yet."""
    if one.debrief is not None and one.debrief.questions:
        return False
    return end_of(one) + ASK_AFTER <= now < end_of(one) + ASK_FOR


def reviews_due(rounds: list[InterviewOut], now: datetime, zone: ZoneInfo) -> list[QuestionReview]:
    """Weak questions whose next review day has come on the person's own clock, oldest due first.
    A missed day stays due."""
    today = now.astimezone(zone).date()
    found = []
    for one in rounds:
        day = end_of(one).astimezone(zone).date()
        for mark in one.debrief.marks if one.debrief else []:
            if not mark.weak or mark.reviews >= len(REVIEW_DAYS):
                continue
            due_on = day + timedelta(days=REVIEW_DAYS[mark.reviews])
            if due_on <= today:
                found.append(
                    QuestionReview(
                        round_id=one.id,
                        question=mark.question,
                        skill=mark.skill,
                        step=mark.reviews,
                        due_on=due_on,
                        job=one.job,
                    )
                )
    return sorted(found, key=lambda q: q.due_on)

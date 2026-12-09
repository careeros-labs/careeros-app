"""A prep plan for one interview round, sized to the time the person has: fixed steps, no AI, and
no claim about the person (it never writes their answers).

Adapted from the old CareerOS app, careeros/interviews/coach.py (`plan`, `ASK_THEM`, `PLANS`). The
old plan pointed at a 60-second intro, a STAR self-check and weak topics from verified evidence;
those are not in this app yet, so their steps say what to do without them.
"""

from typing import Literal

from careeros_api.interviews.schemas import PrepStep, RoundType

Minutes = Literal[10, 30, 60, 180]
MINUTES: tuple[Minutes, ...] = (10, 30, 60, 180)

Kind = Literal["recruiter", "technical", "manager", "client"]

KIND: dict[RoundType, Kind] = {
    "vendor_screen": "recruiter",
    "prime_screen": "recruiter",
    "client_technical": "technical",
    "client_coding": "technical",
    "client_manager": "manager",
    "client_panel": "manager",
    "hr_final": "recruiter",
    "other": "client",
}

ASK_THEM: dict[Kind, tuple[str, ...]] = {
    "recruiter": (
        "What are the next steps and the timeline?",
        "Who will I meet in the next round?",
        "Who is the end client, and is the role remote, hybrid or on site?",
    ),
    "technical": (
        "How does the team review and ship code?",
        "What is the hardest technical problem the team has right now?",
        "What would I work on in the first month?",
    ),
    "manager": (
        "How will you measure success in this role after six months?",
        "What is the team's biggest priority this quarter?",
        "How does the team give feedback?",
    ),
    "client": (
        "Who will I report to day to day?",
        "How long is the engagement expected to run?",
        "How do you report progress and risks to a client?",
    ),
}

_INTRO = "Say who you are and your most recent work in about a minute, only what you really did."
_EXAMPLES = "Note one real example from your own work for each. Situation, task, action, result."
_JOB_POST = ("Read the job post once more", "Underline the three things they ask for most.")
_LOGISTICS = "Check the time, the time zone, the link and the interviewer's name."


def plan(minutes: Minutes, round_type: RoundType) -> tuple[list[PrepStep], list[str]]:
    """The steps (adding up to exactly `minutes`) and the questions to ask them."""
    ask = ASK_THEM[KIND[round_type]]
    steps: dict[Minutes, list[tuple[int, str, str]]] = {
        10: [
            (2, "Say your intro out loud", _INTRO),
            (6, "Think through 3 likely questions", "One real example for each."),
            (2, "Pick 1 question to ask them", ask[0]),
        ],
        30: [
            (5, "Say your intro out loud twice", _INTRO),
            (15, "Practice 3 likely questions", _EXAMPLES + " Under 2 minutes each."),
            (5, *_JOB_POST),
            (5, "Questions to ask and logistics", _LOGISTICS),
        ],
        60: [
            (5, "Say your intro out loud twice", _INTRO),
            (20, "Go through the likely questions", _EXAMPLES),
            (15, "Practice out loud, one question at a time", "Time each answer: under 2 minutes."),
            (10, *_JOB_POST),
            (5, "Pick 2 questions to ask them", " ".join(ask[:2])),
            (5, "Logistics", _LOGISTICS),
        ],
        180: [
            (10, "Say your intro out loud three times", _INTRO + " Time yourself."),
            (40, "Go through the likely questions", _EXAMPLES),
            (45, "Practice out loud, one question at a time", "Time each answer: under 2 minutes."),
            (15, "Break", "Stand up, walk, drink water."),
            (40, *_JOB_POST),
            (15, "Read your resume for this job again", "Mark anything you cannot explain simply."),
            (10, "Pick 3 questions to ask them", " ".join(ask)),
            (5, "Logistics", _LOGISTICS),
        ],
    }
    out = [PrepStep(minutes=m, step=step, detail=detail) for m, step, detail in steps[minutes]]
    return out, list(ask)

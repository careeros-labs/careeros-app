"""A prep plan for one interview round, sized to the time the person has: fixed steps, no AI, and
no claim about the person (it never writes their answers).

Adapted from the old CareerOS app, careeros/interviews/coach.py (`plan`, `ASK_THEM`, `PLANS`). The
old plan pointed at a 60-second intro, a STAR self-check and weak topics from verified evidence.
G3 (book old-app.md row G3, R-255) adds a day plan and fills the plan from the person's own records:
the job's skills with their proof, case studies to say out loud, and their notes, cut to the time.
"""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from careeros_api.applications import ApplicationJobOut
from careeros_api.evidence.schemas import CaseStudyOut, EvidenceOut, SkillProof
from careeros_api.interviews.schemas import (
    AskedBefore,
    InterviewQuestion,
    PrepSkill,
    PrepStar,
    PrepStep,
    PrepStory,
    RoundOut,
    RoundType,
    SayFor,
)
from careeros_api.matching.skills import mentions

Minutes = Literal[10, 30, 60, 180, 480]
MINUTES: tuple[Minutes, ...] = (10, 30, 60, 180, 480)
# How much of the person's records each length has room for, and which spoken case-study version.
SKILLS: dict[Minutes, int] = {10: 3, 30: 5, 60: 8, 180: 8, 480: 12}
STORIES: dict[Minutes, int] = {10: 1, 30: 2, 60: 3, 180: 3, 480: 5}
NOTES: dict[Minutes, int] = {10: 2, 30: 3, 60: 5, 180: 5, 480: 10}
SAY: dict[Minutes, SayFor] = {10: "short", 30: "medium", 60: "long", 180: "long", 480: "long"}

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


def plan(
    minutes: Minutes, round_type: RoundType, unproven: Sequence[str] = ()
) -> tuple[list[PrepStep], list[str]]:
    """The steps (adding up to exactly `minutes`) and the questions to ask them. Skills the job
    names that no confirmed story proves take the place of rereading the job post."""
    ask = ASK_THEM[KIND[round_type]]
    gaps = (
        (
            "Skills the job names that no story proves: " + ", ".join(unproven[:4]),
            "Say honestly what you know and how you would learn the rest.",
        )
        if unproven
        else _JOB_POST
    )
    steps: dict[Minutes, list[tuple[int, str, str]]] = {
        10: [
            (2, "Say your intro out loud", _INTRO),
            (6, "Think through 3 likely questions", "One real example for each."),
            (2, "Pick 1 question to ask them", ask[0]),
        ],
        30: [
            (5, "Say your intro out loud twice", _INTRO),
            (15, "Practice 3 likely questions", _EXAMPLES + " Under 2 minutes each."),
            (5, *gaps),
            (5, "Questions to ask and logistics", _LOGISTICS),
        ],
        60: [
            (5, "Say your intro out loud twice", _INTRO),
            (20, "Go through the likely questions", _EXAMPLES),
            (15, "Practice out loud, one question at a time", "Time each answer: under 2 minutes."),
            (10, *gaps),
            (5, "Pick 2 questions to ask them", " ".join(ask[:2])),
            (5, "Logistics", _LOGISTICS),
        ],
        180: [
            (10, "Say your intro out loud three times", _INTRO + " Time yourself."),
            (40, "Go through the likely questions", _EXAMPLES),
            (45, "Practice out loud, one question at a time", "Time each answer: under 2 minutes."),
            (15, "Break", "Stand up, walk, drink water."),
            (40, *gaps),
            (15, "Read your resume for this job again", "Mark anything you cannot explain simply."),
            (10, "Pick 3 questions to ask them", " ".join(ask)),
            (5, "Logistics", _LOGISTICS),
        ],
        480: [
            (20, "Say your intro out loud three times", _INTRO + " Time yourself."),
            (90, "Go through the likely questions", _EXAMPLES),
            (60, "Say your stories out loud", "The 2-minute version of each case study below."),
            (90, "Practice out loud, one question at a time", "Time each answer: under 2 minutes."),
            (30, "Break", "Stand up, walk, eat something."),
            (90, *gaps),
            (40, "Read your resume for this job again", "Mark anything you cannot explain simply."),
            (20, "Read your notes on this job", "The notes below, and what you want to ask."),
            (20, "Pick 3 questions to ask them", " ".join(ask)),
            (20, "Logistics", _LOGISTICS),
        ],
    }
    out = [PrepStep(minutes=m, step=step, detail=detail) for m, step, detail in steps[minutes]]
    return out, list(ask)


def job_skills(minutes: Minutes, job_text: str, proof: list[SkillProof]) -> list[PrepSkill]:
    """The person's skills the job names, the unproven ones first (they need an honest answer).
    shortcut: only skills the person lists or a story names; add the shared known-skills list
    when it is on main (#87), so skills they never listed show up as "none"."""
    named = [p for p in proof if mentions(p.skill, job_text)]
    named.sort(key=lambda p: p.level == "proven")  # stable: keeps the person's own order
    return [PrepSkill(skill=p.skill, level=p.level) for p in named[: SKILLS[minutes]]]


def stories_for(
    minutes: Minutes,
    skills: list[PrepSkill],
    studies: list[CaseStudyOut],
    items: dict[UUID, EvidenceOut],
) -> list[PrepStory]:
    """Case studies whose confirmed stories show the job's skills, the most skills first."""
    wanted = {s.skill.casefold(): s.skill for s in skills}
    found = []
    for study in studies:
        shown = {
            wanted[name.casefold()]
            for i in study.evidence_ids
            if (item := items.get(i)) is not None and item.verified
            for name in item.skills
            if name.casefold() in wanted
        }
        if shown:
            found.append(PrepStory(case_study_id=study.id, title=study.title, skills=sorted(shown)))
    found.sort(key=lambda s: -len(s.skills))
    return found[: STORIES[minutes]]


def star_stories(skills: list[PrepSkill], items: dict[UUID, EvidenceOut]) -> list[PrepStar]:
    """For each skill the job names, the person's own confirmed story in STAR parts, or a gap.
    Nothing is written for a skill with no confirmed story (H1)."""
    found = []
    for skill in skills:
        item = next(
            (
                i
                for i in items.values()
                if i.verified
                and (i.action or i.built)
                and skill.skill.casefold() in {n.casefold() for n in i.skills}
            ),
            None,
        )
        if item is None:
            found.append(
                PrepStar(
                    skill=skill.skill,
                    gap=True,
                    evidence_id=None,
                    missing="No confirmed story yet. Add one in Evidence, or say honestly that"
                    " you have not done this.",
                )
            )
        else:
            found.append(
                PrepStar(
                    skill=skill.skill,
                    gap=False,
                    evidence_id=item.id,
                    situation=item.situation,
                    action=item.action or item.built,
                    result=item.result,
                )
            )
    return found


ASKED_MAX = 20


def asked_before(
    company: str | None, rounds: list[RoundOut], jobs: dict[UUID, ApplicationJobOut]
) -> list[AskedBefore]:
    """CO-INT-05: the question lines of the person's own debriefs of rounds at this company,
    newest round first, each round's lines in the order written."""
    if not company:
        return []
    found = []
    for one in sorted(rounds, key=lambda r: r.starts_at, reverse=True):
        job = jobs.get(one.application_id)
        if job is None or (job.company_name or "").casefold() != company.casefold():
            continue
        text = one.debrief.questions if one.debrief else None
        marks = {m.question: m for m in one.debrief.marks} if one.debrief else {}
        for line in (text or "").splitlines():
            if line.strip():
                mark = marks.get(line.strip())
                found.append(
                    AskedBefore(
                        question=line.strip(),
                        asked_at=one.starts_at,
                        round_type=one.round_type,
                        job_title=job.title,
                        skill=mark.skill if mark else None,
                        felt_weak=mark.weak if mark else False,
                    )
                )
    return found[:ASKED_MAX]


QUESTIONS_MAX = 8
QUESTIONS_FROM_SKILLS = 5


def likely_questions(skills: list[PrepSkill], asked: list[AskedBefore]) -> list[InterviewQuestion]:
    """CO-INT-01: a question per skill the posting names (a fixed sentence, not a claim about the
    employer), then the person's own logged questions at this company. At most 8, skills first."""
    found = [
        InterviewQuestion(
            text=f"Tell me about your work with {s.skill}.",
            reason=f"Because the posting asks for {s.skill}.",
            source="posting",
        )
        for s in skills[:QUESTIONS_FROM_SKILLS]
    ]
    seen = set()
    for a in asked:
        if a.question.casefold() in seen:
            continue
        seen.add(a.question.casefold())
        day = f"{a.asked_at:%b} {a.asked_at.day}, {a.asked_at.year}"  # UTC day, no zone known here
        found.append(
            InterviewQuestion(
                text=a.question,
                reason=f"Asked at an earlier round there, on {day}.",
                source="your_log",
            )
        )
    return found[:QUESTIONS_MAX]

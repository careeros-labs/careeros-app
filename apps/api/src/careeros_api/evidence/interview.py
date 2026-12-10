"""CO-EVD-04: a short guided interview that turns one skill into a DRAFT story. It asks only about
skills the person's matching jobs need and that no confirmed story proves yet. Three required
questions and two optional ones; text only, no AI; nothing counts until the person confirms."""

from datetime import UTC, datetime, timedelta
from uuid import uuid7

import anyio
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import (
    EvidenceInterviewIn,
    EvidenceInterviewOut,
    EvidenceOut,
    Question,
    SkillToProve,
)
from careeros_api.evidence.service import (
    evidence_out,
    evidence_rows,
    list_evidence,
    names_skill,
    seal_story,
)
from careeros_api.identity import Principal
from careeros_api.jobs.repo import fresh_jobs
from careeros_api.jobs.service import job_card
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import default_preferences
from careeros_api.today.service import CANDIDATES

WINDOW = timedelta(days=30)
MAX_SKILLS = 5
TEXT_CAP = 8_000  # the first part of a posting names its skills; keeps the count fast
QUESTIONS = [
    Question(key="built", text="What did you build or change with {skill}?", required=True),
    Question(key="tools_how", text="Which tools did you use, and how?", required=True),
    Question(
        key="result", text="What changed after? Give a number only if you know it.", required=True
    ),
    Question(key="collaboration", text="Who did you work with?", required=False),
    Question(key="challenge", text="What was hard, and how did you solve it?", required=False),
]


def _count(skills: list[str], texts: list[str]) -> dict[str, int]:
    return {skill: sum(names_skill(skill, text) for text in texts) for skill in skills}


async def skills_to_prove(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> EvidenceInterviewOut:
    """shortcut: the candidates are the person's own skills and the skills their stories name;
    add the shared "known" skills list once it is on main (#87)."""
    bank = await list_evidence(pool, kek, who)
    levels = {p.skill.casefold(): p for p in bank.proof}
    open_skills = [p.skill for p in bank.proof if p.level != "proven"]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        rows = []
        if prefs is not None and open_skills:
            words = [word for title in prefs.get("titles") or [] for word in title.split()]
            since = datetime.now(UTC) - WINDOW
            rows = await fresh_jobs(conn, who.workspace_id, since, words, CANDIDATES)
    matching = [
        f"{row['title']}\n{(row.get('raw_text') or '')[:TEXT_CAP]}"
        for row in rows
        if (card := job_card(row, None, prefs)).fit is not None and card.fit.label != "low"
    ]
    # Pure CPU: off the event loop, so other requests keep moving.
    counts = await anyio.to_thread.run_sync(_count, open_skills, matching)
    ranked = sorted((s for s in open_skills if counts[s]), key=lambda s: (-counts[s], s.casefold()))
    return EvidenceInterviewOut(
        skills=[
            SkillToProve(skill=s, jobs=counts[s], level=levels[s.casefold()].level)
            for s in ranked[:MAX_SKILLS]
        ],
        questions=QUESTIONS,
    )


async def answer(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: EvidenceInterviewIn
) -> EvidenceOut:
    """The answers as one DRAFT story (origin interview) the person confirms on the bank."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        return await draft(conn, kek, who, body)


async def draft(
    conn: AsyncConnection, kek: Kek, who: Principal, body: EvidenceInterviewIn
) -> EvidenceOut:
    """Inside the caller's transaction, so a finished project brief and its story land together."""
    story = {
        "built": body.built,
        "tools": [{"tool": body.skill, "how_used": body.tools_how}],
        "result": body.result,
        "collaboration": body.collaboration,
        "challenge": body.challenge,
        "skills": [body.skill],
    }
    row_id = uuid7()
    dek = await crypto.data_key(conn, kek, who.user_id)
    await conn.execute(
        "INSERT INTO evidence (id, workspace_id, user_id, origin, verified, body_enc)"
        " VALUES (%s, %s, %s, 'interview', false, %s)",
        (row_id, who.workspace_id, who.user_id, seal_story(dek, who, row_id, story)),
    )
    return evidence_out(dek, who, (await evidence_rows(conn, who, row_id))[0])

"""L5 career-path adviser: which path (backend, data, applied AI) the person's own records point to.

Ported from careeros web/pages/career_tools.py (R-415). Rules only: words per path in
rules/career_paths.json, counted in confirmed stories (drafts do not count) and in open tracked
jobs. A labelled suggestion from counts, not career advice.
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.career_paths.schemas import CareerPathsOut, PathCount, Source
from careeros_api.evidence.service import list_evidence
from careeros_api.identity import Principal
from careeros_api.matching.skills import exact_word, mentions
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "career_paths.json"
ENDED = ["rejected", "withdrawn", "ghosted"]
MAX_JOBS = 300
TEXT_CAP = 8_000  # the first part of a posting names its stack; keeps the count fast


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(RULES_FILE.read_text())
    return data


def _says(word: str, text: str) -> bool:
    """Through the shared skill matcher, so "go above and beyond" is not Go and "5 ml" is not ML."""
    return exact_word(word, text) if word in rules()["exact_case"] else mentions(word, text)


def _points_to(words: list[str], text: str) -> bool:
    return any(_says(word, text) for word in words)


def rank(stories: list[str], jobs: list[str]) -> list[PathCount]:
    """Paths with a story first, then by job count, then by story count."""
    counts = [
        PathCount(
            path=name,
            stories=sum(_points_to(words, t) for t in stories),
            jobs=sum(_points_to(words, t) for t in jobs),
        )
        for name, words in rules()["paths"].items()
    ]
    return sorted(counts, key=lambda p: (p.stories > 0, p.jobs, p.stories), reverse=True)


async def career_paths(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> CareerPathsOut:
    bank = await list_evidence(pool, kek, who)
    stories = [
        " ".join(
            [str(v) for k, v in item.model_dump().items() if isinstance(v, str) and k != "origin"]
            + [f"{t.tool} {t.how_used or ''}" for t in item.tools]
            + item.skills
        )
        for item in bank.items
        if item.verified
    ]
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        cur = await conn.execute(
            "SELECT j.title || ' ' || left(j.raw_text, %s) FROM applications a"
            " JOIN jobs j ON j.id = a.job_id"
            " WHERE a.workspace_id = %s AND a.user_id = %s AND j.status = 'active'"
            " AND a.stage <> ALL(%s) ORDER BY a.stage_changed_at DESC LIMIT %s",
            (TEXT_CAP, who.workspace_id, who.user_id, ENDED, MAX_JOBS),
        )
        jobs = [row[0] for row in await cur.fetchall()]
    # Pure CPU: off the event loop, so other requests keep moving.
    paths = await anyio.to_thread.run_sync(rank, stories, jobs)
    best = paths[0].path if paths and paths[0].stories and paths[0].jobs else None
    return CareerPathsOut(paths=paths, best=best, sources=[Source(**s) for s in rules()["sources"]])

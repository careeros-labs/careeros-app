"""Resume lines -> evidence DRAFTS (CO-EVD-02/05; book work/resume.md L385: "imports make drafts
that need a click"). A bullet under a dated role in the Experience section becomes one draft with
that role's employer; the person confirms each one. Rules only; nothing is confirmed here."""

from typing import Any
from uuid import uuid7

from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.service import actions_in, seal_story
from careeros_api.identity import Principal
from careeros_api.linkedin.check import BULLETS, DATES, EXPERIENCE, OTHER, employer, norm
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.sensitive import find as sensitive_kind
from careeros_api.profile import service as profile

MIN_LINE = 12
MAX_DRAFTS = 60


def drafts_from(lines: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """[(line number, text)] -> [{action, where, source_line}] for bullets under a dated role.
    A line with a sensitive number is skipped; an employer name with one is left out."""
    section, where, out = None, "", []
    for n, raw in lines:
        line = raw.strip()
        if not line:
            continue
        head = line.rstrip(":").strip().casefold()
        if len(line) <= 40 and (head in EXPERIENCE or head in OTHER):
            section, where = ("experience" if head in EXPERIENCE else head), ""
            continue
        if section != "experience":
            continue
        if line[0] not in BULLETS and DATES.search(line):
            found = employer(line)[:200]
            where = found if sensitive_kind(found) is None else ""
            continue
        text = line.lstrip(BULLETS + " \t").strip()
        if line[0] in BULLETS and where and len(text) >= MIN_LINE and sensitive_kind(text) is None:
            out.append({"action": text[:2000], "where": where, "source_line": n})
    return out[:MAX_DRAFTS]


async def import_resume(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # The person's own newest resume, never another member's in a shared workspace.
        cur = await conn.execute(
            "SELECT id FROM resumes WHERE workspace_id = %s AND user_id = %s"
            " ORDER BY created_at DESC, id DESC LIMIT 1",
            (who.workspace_id, who.user_id),
        )
        newest = await cur.fetchone()
    if newest is None:
        return {"made": 0, "message": "Upload a resume first."}
    lines = await profile.resume_lines(pool, kek, who, newest[0])
    candidates = drafts_from([(line.n, line.text) for line in lines.lines])
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # One import at a time per person: a double click or two tabs cannot both pass the
        # "already have it" check before the other's drafts are in.
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"evidence_import:{who.user_id}",),
        )
        dek = await crypto.data_key(conn, kek, who.user_id)
        have = {norm(action) for action in await actions_in(conn, dek, who)}
        drafts = [d for d in candidates if norm(d["action"]) not in have]
        for draft in drafts:
            row_id = uuid7()
            story = {"action": draft["action"], "where": draft["where"] or None}
            await conn.execute(
                "INSERT INTO evidence (id, workspace_id, user_id, origin, verified, body_enc,"
                " source_line) VALUES (%s, %s, %s, 'resume', false, %s, %s)",
                (
                    row_id,
                    who.workspace_id,
                    who.user_id,
                    seal_story(dek, who, row_id, story),
                    draft["source_line"],
                ),
            )
    made = len(drafts)
    message = (
        f"{made} draft{'' if made == 1 else 's'} made. Check them: none count until you confirm."
        if made
        else "No new lines to bring in from your newest resume."
    )
    return {"made": made, "message": message}

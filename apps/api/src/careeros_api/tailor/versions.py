"""Resume versions: approved tailored resumes, their Word file, and pins.

A pin says "use this version for this company" (or this end client), so a recruiter who sees the
person twice sees the same resume. Pins are kept by the normalised name ("Acme, Inc." = "ACME").
"""

import io
import re
from collections.abc import Collection, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any, Literal
from uuid import UUID

import anyio
import docx
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.service import list_evidence, skill_names
from careeros_api.identity import Principal
from careeros_api.jobs.repo import get_job
from careeros_api.jobs.requisitions import end_client, norm_company
from careeros_api.matching.eligibility import rules
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import ConflictError, NotFoundError
from careeros_api.platform.pagination import read_cursor, write_cursor
from careeros_api.profile.resume_text import without_controls
from careeros_api.profile.schemas import Preferences
from careeros_api.profile.service import (
    confirmed_clients,
    default_preferences,
    export_engagements,
    fill_snapshot,
)
from careeros_api.roles.rubric import resume_tools, with_resume_tools
from careeros_api.roles.schemas import JobPriority
from careeros_api.tailor import consultant, repo, service
from careeros_api.tailor.keyword_check import check, skills_of
from careeros_api.tailor.parser_view import read_back
from careeros_api.tailor.schemas import (
    DocumentOut,
    KeywordCheckOut,
    ParserViewOut,
    PinnedFor,
    PinOut,
    VersionListOut,
    VersionOut,
)

Layout = Literal["plain", "consultant"]
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def list_versions(
    pool: AsyncConnectionPool, who: Principal, cursor: str | None, limit: int
) -> VersionListOut:
    after = read_cursor(cursor) if cursor else None
    async with _tx(pool, who) as conn:
        rows = await repo.versions(conn, who.user_id, after, limit + 1)
    last = rows[limit - 1] if len(rows) > limit else None
    return VersionListOut(
        items=[
            VersionOut(**r, document_id=r["id"], end_client=end_client(r["raw_text"]))
            for r in rows[:limit]
        ],
        next_cursor=write_cursor(last["approved_at"], last["id"]) if last else None,
    )


async def word_file(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document_id: UUID, layout: Layout = "plain"
) -> tuple[str, bytes]:
    """(file name, .docx bytes): one plain paragraph per approved line; no tables, columns or
    pictures for a parser to trip on. The consultant layout adds the job headings, Environment
    lines and work status of consultant.layout, and names the file First_Last_Role."""
    async with _tx(pool, who) as conn:
        found = await _mine(conn, who, document_id)
    document = await service.get_document(pool, kek, who, document_id)
    words = f"{found['company'] or ''} {found['job_title']} {document.kind.replace('_', ' ')}"
    name = "-".join(re.findall(r"[A-Za-z0-9]+", words))
    _, content = await export_file(pool, kek, who, document, layout)
    if layout == "plain":
        return name[:120] + ".docx", content
    person = re.findall(r"[A-Za-z0-9]+", (await fill_snapshot(pool, kek, who)).full_name or "")
    role = "".join(re.findall(r"[A-Za-z0-9]+", found["job_title"]))
    name = "_".join([*person, role]) if person else name
    return name[:120] + ".docx", content


async def export_file(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document: DocumentOut, layout: Layout
) -> tuple[list[str], bytes]:
    """(the paragraphs written, the .docx bytes) of a document in a layout: the Word download and
    the parser view use the very same file."""
    lines = [without_controls(line.text) for line in document.lines]
    if layout == "plain":
        return lines, as_docx(lines)
    async with _tx(pool, who) as conn:
        prefs = await default_preferences(conn, kek, who.workspace_id)
        clients = await confirmed_clients(conn, kek, who, document.resume_id)
    saved = Preferences.model_validate(prefs or {})
    status = saved.work_status if saved.work_status_consent else None
    label = rules()["statuses"].get(status or "") if status != "other" else None
    return consultant_docx(lines, [*saved.skills, *consultant.KNOWN_SKILLS], label, clients)


async def keyword_check(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document_id: UUID
) -> KeywordCheckOut:
    """CO-ATS-01/02: the person's own document against its job's skills (matching/coverage)."""
    document = await service.get_document(pool, kek, who, document_id)
    async with _tx(pool, who) as conn:
        row = await get_job(conn, document.job_id)
        prefs = await default_preferences(conn, kek, who.workspace_id) or {}
    if row is None:
        raise NotFoundError
    bank = await list_evidence(pool, kek, who)
    own = [s for s in prefs.get("skills") or [] if isinstance(s, str)]
    mine = skill_names(own, bank.items)
    text, company = row["raw_text"] or "", row["company_name"]
    entries = await export_engagements(pool, kek, who)

    # The rubric's own steps, so a tool on a confirmed resume entry is "mentioned" on both panels.
    def found() -> list[JobPriority]:
        return with_resume_tools(skills_of(text, company, mine, bank.items), resume_tools(entries))

    # Pure CPU: off the event loop, so other requests keep moving.
    return check([line.text for line in document.lines], await anyio.to_thread.run_sync(found))


async def parser_view(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, document_id: UUID, layout: Layout = "plain"
) -> ParserViewOut:
    """CO-ATS-03: the person's own document (a draft too) exported in the layout they download and
    read back by our parser, in a worker thread."""
    document = await service.get_document(pool, kek, who, document_id)
    texts, exported = await export_file(pool, kek, who, document, layout)
    return await anyio.to_thread.run_sync(read_back, texts, exported)


def as_docx(lines: list[str], bold: Collection[int] = ()) -> bytes:
    """One paragraph per line; the lines numbered in `bold` (from 0) are bold."""
    file = docx.Document()
    # Word shows these in File > Info, and a recruiter may too.
    file.core_properties.author = file.core_properties.comments = file.core_properties.title = ""
    for n, line in enumerate(lines):
        # Resumes stored before uploads dropped control characters may still hold some.
        if n in bold:
            file.add_paragraph().add_run(without_controls(line)).bold = True
        else:
            file.add_paragraph(without_controls(line))
    out = io.BytesIO()
    file.save(out)
    return out.getvalue()


def consultant_docx(
    lines: list[str],
    skills: list[str],
    work_status: str | None,
    clients: Mapping[str, str] | None = None,
) -> tuple[list[str], bytes]:
    """(the paragraphs, the .docx) of consultant.layout, read from clean lines and written like
    as_docx, so a control character neither splits a job line nor breaks the file."""
    clean = list(map(without_controls, lines))
    paragraphs = consultant.layout(clean, skills, work_status, clients)
    texts = [without_controls(text) for text, _ in paragraphs]
    return texts, as_docx(texts, [n for n, (_, bold) in enumerate(paragraphs) if bold])


async def pin(
    pool: AsyncConnectionPool, who: Principal, document_id: UUID, on: PinnedFor
) -> PinOut:
    async with _tx(pool, who) as conn:
        found = await _mine(conn, who, document_id)
        name = found["company"] if on == "company" else end_client(found["raw_text"])
        if name is None or not norm_company(name) or found["kind"] != "resume":
            raise ConflictError  # a letter, or a posting that names no end client
        row = {"workspace_id": who.workspace_id, "user_id": who.user_id, "on": on}
        await repo.pin(conn, row | {"document_id": document_id, "key": norm_company(name)})
    return PinOut(document_id=document_id, on=on, name=name)


async def unpin(pool: AsyncConnectionPool, who: Principal, document_id: UUID, on: str) -> None:
    async with _tx(pool, who) as conn:
        await _mine(conn, who, document_id)
        await repo.unpin(conn, document_id, on)


async def job_pins(pool: AsyncConnectionPool, who: Principal, job_id: UUID) -> list[PinOut]:
    """The person's pinned versions for this job's company or end client, for the tailor screen."""
    async with _tx(pool, who) as conn:
        job = await get_job(conn, job_id)
        if job is None:
            raise NotFoundError
        names = {"company": job["company_name"], "end_client": end_client(job["raw_text"])}
        keys = (norm_company(names["company"]), norm_company(names["end_client"]))
        found = await repo.pins(conn, *keys)
    return [
        PinOut(document_id=p["document_id"], on=p["pinned_for"], name=names[p["pinned_for"]])
        for p in found
    ]


async def _mine(conn: AsyncConnection, who: Principal, document_id: UUID) -> dict[str, Any]:
    """The person's own approved or sent document; 404 for anyone else's, 409 for a draft."""
    found = await repo.version(conn, document_id)
    if found is None or found["user_id"] != who.user_id:
        raise NotFoundError
    if found["status"] == "draft":
        raise ConflictError
    return found


def _tx(pool: AsyncConnectionPool, who: Principal) -> AbstractAsyncContextManager[AsyncConnection]:
    return scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id)

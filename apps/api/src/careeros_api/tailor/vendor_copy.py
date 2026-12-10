"""What did the vendor send in my name? The vendor's re-formatted copy of a resume, compared with
the version the person sent, by rules only: skills or years the vendor added (with the evidence
bank's proof), changed dates and titles, and jobs left out or added. Re-wording and layout are
not shown. The vendor's file is read in memory and forgotten; its text is data, never orders."""

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from uuid import UUID

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import application_owner
from careeros_api.evidence.schemas import ProofLevel
from careeros_api.evidence.service import list_evidence, proof_for
from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.linkedin.check import EXPERIENCE, OTHER, linkedin_roles, norm, resume_roles
from careeros_api.mail.replies import GAP
from careeros_api.matching.skills import has_skill, known_skills
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError, NotFoundError
from careeros_api.profile.resume_text import file_type, text_lines
from careeros_api.tailor import repo, service
from careeros_api.tailor.schemas import (
    VendorResumeAddedLine,
    VendorResumeCheckOut,
    VendorResumeDateChange,
    VendorResumeDiff,
)
from careeros_api.tailor.versions import _mine

# A resume is a few pages; a longer file is cut, so a hostile one cannot stall a worker.
MAX_CHARS = 40_000
MAX_LINE = 300
MAX_ADDED = 30
_YEARS = re.compile(r"\b\d{1,2}\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
_LABEL = re.compile(
    r"^(?:end client|client|employer|company|role|title|position|duration|dates?|period)\s*:\s*",
    re.IGNORECASE,
)
_RANK = {"none": 0, "mentioned": 1, "proven": 2}


class VendorResumeVersionNeededError(AppError):
    status = 422
    code = "validation_failed"
    message = "No resume version is linked to this job. Pick the version you sent."


def _cut(lines: list[str]) -> tuple[list[str], bool]:
    out: list[str] = []
    size = 0
    for line in lines:
        line = _LABEL.sub("", line.strip()[:MAX_LINE])
        size += len(line) + 1
        if size > MAX_CHARS:
            return out, True
        out.append(line)
    return out, False


def _jobs(lines: list[str]) -> list[str]:
    """The vendor's lines outside Education, Skills and the other non-job sections."""
    keep, inside = [], True
    for line in lines:
        head = line.rstrip(":").strip().casefold()
        if len(line) <= 40 and (head in EXPERIENCE or head in OTHER):
            inside = head in EXPERIENCE
        elif inside:
            keep.append(line)
    return keep


def _span(role: dict[str, str]) -> str:
    return f"{role['start']} to {role['end']}"


def _same_dates(a: dict[str, str], b: dict[str, str]) -> bool:
    # A year alone ("2021") agrees with a month in it ("2021-03").
    return all(
        x.startswith(y) or y.startswith(x) for x, y in ((a[k], b[k]) for k in ("start", "end"))
    )


def _added(
    sent_text: str, vendor: list[str], proof: Callable[[str], ProofLevel], vocabulary: list[str]
) -> list[VendorResumeAddedLine]:
    """Vendor lines with a skill the sent version never names, or a "5 years" it never says."""
    vendor_text, sent_norm = "\n".join(vendor), f" {norm(sent_text)} "
    new_skills = [
        s for s in vocabulary if has_skill(s, vendor_text) and not has_skill(s, sent_text)
    ]
    added: list[VendorResumeAddedLine] = []
    for line in dict.fromkeys(vendor):
        if len(added) == MAX_ADDED or f" {norm(line)} " in sent_norm:
            continue
        skills = [s for s in new_skills if has_skill(s, line)]
        years = [y for y in _YEARS.findall(line) if f" {norm(y)} " not in sent_norm]
        if years and not skills:
            skills = [s for s in vocabulary if has_skill(s, line)]
        if skills or years:
            levels: list[ProofLevel] = [proof(s) for s in skills] or ["none"]
            weakest = min(levels, key=_RANK.__getitem__)
            added.append(VendorResumeAddedLine(text=line, skills=skills, evidence=weakest))
    return added


def _jobs_diff(
    sent_text: str, vendor: list[str], today: date
) -> tuple[list[VendorResumeDateChange], list[str], list[str]]:
    """(dates changed, titles changed and jobs left out or added, the asks for the draft)."""
    theirs = {
        norm_company(r["employer"]): r for r in linkedin_roles("\n".join(_jobs(vendor)), today)
    }
    dates, roles, asks = [], [], []
    mine = resume_roles(sent_text, today)
    for r in mine:
        name, found = r["employer"], theirs.get(norm_company(r["employer"]))
        if found is None:
            roles.append(f"{name} is in your resume but not in the vendor's copy.")
            asks.append(f"{name}: please keep this job, as in my resume.")
            continue
        if "start" in r and "start" in found and not _same_dates(r, found):
            dates.append(VendorResumeDateChange(employer=name, yours=_span(r), theirs=_span(found)))
            asks.append(f"{name}: please keep my dates, {_span(r)}.")
        if r.get("role") and found.get("role") and norm(r["role"]) != norm(found["role"]):
            roles.append(f"{name}: the vendor's copy says {found['role']}; yours says {r['role']}.")
            asks.append(f"{name}: please keep my title, {r['role']}.")
    known = {norm_company(r["employer"]) for r in mine}
    for key, r in theirs.items():
        if key not in known:
            roles.append(f"The vendor's copy lists {r['employer']}; your resume does not.")
            asks.append(f"{r['employer']}: please remove this job.")
    return dates, roles, asks


def compare(
    sent: list[str],
    vendor: list[str],
    proof: Callable[[str], ProofLevel],
    vocabulary: list[str],
    today: date,
) -> VendorResumeDiff:
    sent, _ = _cut(sent)
    vendor, partial = _cut(vendor)
    sent_text = "\n".join(sent)
    added = _added(sent_text, vendor, proof, vocabulary)
    dates, roles, asks = _jobs_diff(sent_text, vendor, today)
    asks = [f'"{a.text}": please remove it.' for a in added] + asks
    draft = None
    if asks:
        draft = (
            f"Hi {GAP.format('name')},\n\nThanks for sharing the resume you will submit. Please"
            " remove or correct these lines before it goes to the client:\n\n"
            + "\n".join(f"- {ask}" for ask in asks)
            + "\n\nThey are not in my resume as written. Please send me the corrected copy before"
            f" you submit it.\n\nThank you,\n{GAP.format('your name')}"
        )
    return VendorResumeDiff(
        added=added, dates_changed=dates, roles_changed=roles, draft=draft, partial=partial
    )


async def check(
    pool: AsyncConnectionPool,
    kek: Kek,
    who: Principal,
    application_id: UUID,
    body: bytes,
    version_id: UUID | None,
) -> VendorResumeCheckOut:
    """Compare the uploaded vendor copy with `version_id`, or else with the newest approved or
    sent version for the application's job. 404 for anyone else's application or version."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        if await application_owner(conn, who.workspace_id, application_id) != who.user_id:
            raise NotFoundError
        version_id = version_id or await repo.version_for_application(
            conn, who.workspace_id, who.user_id, application_id
        )
        if version_id is None:
            raise VendorResumeVersionNeededError
        if (await _mine(conn, who, version_id))["kind"] != "resume":
            raise NotFoundError
    vendor = await anyio.to_thread.run_sync(text_lines, body, file_type(body))
    sent = [line.text for line in (await service.get_document(pool, kek, who, version_id)).lines]
    bank = await list_evidence(pool, kek, who)
    listed = [p.skill for p in bank.proof]
    diff = await anyio.to_thread.run_sync(
        compare,
        sent,
        vendor,
        lambda skill: proof_for([skill], bank.items, listed)[0],
        list(dict.fromkeys([*known_skills(), *listed])),
        datetime.now(UTC).date(),
    )
    return VendorResumeCheckOut(version_id=version_id, **diff.model_dump())

"""What did the vendor send in my name? The vendor's re-formatted copy of a resume, compared with
the version the person sent, by rules only: skills or years the vendor added (with the evidence
bank's proof), changed dates and titles, and jobs left out or added. Re-wording and layout are
not shown. The vendor's file is read in memory and forgotten; its text is data, never orders."""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

import anyio
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.service import application_owner
from careeros_api.evidence.schemas import ProofLevel
from careeros_api.evidence.service import list_evidence, proof_for
from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.linkedin.check import (
    BULLETS,
    DATES,
    EXPERIENCE,
    OTHER,
    TITLE_WORDS,
    _agree,
    _parts,
    _when,
    norm,
)
from careeros_api.mail.replies import GAP
from careeros_api.matching.skills import has_skill, known_skills, written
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
MAX_LINE = 300  # only for showing a line; the whole line is compared
MAX_ADDED = 30  # each list, and the draft's asks
MAX_JOBS = 60
MAX_CLAIMS = 100  # "N years" clauses read per side
SHORT = 60  # a job's name, title or place line; a longer line is a sentence
_YEARS = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
_CLAUSE = re.compile(r"[,;|]")
_CONTACT = re.compile(r"@|https?:|www\.|\d{3}\D?\d{3}\D?\d{4}")
_LABEL = re.compile(
    r"^(?:end client|client|employer|company|role|title|position|duration|dates?|period)\s*:\s*",
    re.IGNORECASE,
)
_RANK = {"none": 0, "mentioned": 1, "proven": 2}


class VendorResumeVersionNeededError(AppError):
    status = 422
    code = "validation_failed"
    message = "No resume version is linked to this job. Pick the version you sent."


@dataclass
class _Job:
    names: list[str]  # the parts that are not a title: employer, place, as written
    title: str
    start: str
    end: str


def _cut(lines: list[str]) -> tuple[list[str], bool]:
    """The lines up to MAX_CHARS in all, and whether anything was left out."""
    out: list[str] = []
    size = 0
    for line in lines:
        size += len(line) + 1
        if size > MAX_CHARS:
            return out, True
        out.append(line.strip())
    return out, False


def _heading(line: str) -> str | None:
    head = line.rstrip(":").strip().casefold()
    return head if len(line) <= 40 and (head in EXPERIENCE or head in OTHER) else None


def _short(line: str | None) -> bool:
    return bool(line) and len(line or "") <= SHORT and not DATES.search(line or "")


def _near(kept: list[str | None], n: int, step: int, limit: int) -> list[str]:
    """Up to `limit` short lines next to line n, walking by `step`, in reading order."""
    out: list[str] = []
    k = n + step
    while len(out) < limit and 0 <= k < len(kept) and _short(kept[k]):
        out.append(kept[k] or "")
        k += step
    return out[::-1] if step < 0 else out


def _usable(lines: list[str]) -> list[str | None]:
    """The Experience part (all lines when there is no such heading); None for a heading,
    another part, a bullet or contact details."""
    inside = not any(_heading(line) in EXPERIENCE for line in lines)
    kept: list[str | None] = []
    for line in lines:
        if head := _heading(line):
            inside = head in EXPERIENCE
            kept.append(None)
        elif inside and line[:1] not in BULLETS and not _CONTACT.search(line):
            kept.append(_LABEL.sub("", line))
        else:
            kept.append(None)
    return kept


def _jobs(lines: list[str]) -> list[_Job]:
    """Each dated line of the Experience part. When it holds no employer, the short lines above
    it are read too ("Example Bank" / "Engineer" / "2019 - 2023"); when it holds no title, the
    short lines right below it ("Example Bank | Dallas | 2019 - 2023" / "Engineer")."""
    kept, jobs = _usable(lines), []
    for n, line in enumerate(kept):
        found = DATES.search(line) if line else None
        if line is None or found is None:
            continue
        own = _parts(line)
        if not any(not TITLE_WORDS.search(p) for p in own):
            texts = [*_near(kept, n, -1, 3), line]
        elif not any(TITLE_WORDS.search(p) for p in own):
            texts = [line, *_near(kept, n, 1, 2)]
        else:
            texts = [line]
        parts = [p for text in texts for p in _parts(text)]
        jobs.append(
            _Job(
                names=[p for p in parts if not TITLE_WORDS.search(p)],
                title=next((p for p in parts if TITLE_WORDS.search(p)), ""),
                start=_when(found["start"]),
                end=_when(found["end"]),
            )
        )
    return jobs


def _keys(jobs: list[_Job]) -> tuple[list[set[str]], Counter[str]]:
    """Each job's name keys, and how many jobs on this side have each key."""
    keys = [{norm_company(n) for n in job.names} - {""} for job in jobs]
    return keys, Counter(k for ks in keys for k in ks)


def _year(when: str) -> int:
    return int(when[:4]) if when[:4].isdigit() else 9999 if when == "present" else 0


def _gap(a: _Job, b: _Job) -> int:
    return abs(_year(a.start) - _year(b.start)) + abs(_year(a.end) - _year(b.end))


def _match(mine: list[_Job], theirs: list[_Job]) -> dict[int, int]:
    """Sent job -> vendor job. First by a name only one job on each side has (an employer, not
    a city several jobs share). Then the jobs whose every name is shared by several jobs on a
    side (one employer, a promotion) pair up by those names, nearest dates first."""
    (my_keys, my_count), (their_keys, their_count) = _keys(mine), _keys(theirs)

    def unique(i: int, j: int) -> int:
        return sum(my_count[k] == 1 == their_count[k] for k in my_keys[i] & their_keys[j])

    pairs: dict[int, int] = {}
    for i in range(len(mine)):
        score, j = max(
            ((unique(i, j), j) for j in range(len(theirs)) if j not in pairs.values()),
            default=(0, -1),
        )
        if score:
            pairs[i] = j
    many = {k for k in my_count | their_count if my_count[k] > 1 or their_count[k] > 1}
    shared_mine = [i for i, ks in enumerate(my_keys) if ks <= many]
    shared_theirs = [j for j, ks in enumerate(their_keys) if ks <= many]
    near = sorted(
        (_gap(mine[i], theirs[j]), i, j)
        for i in shared_mine
        for j in shared_theirs
        if i not in pairs and j not in pairs.values() and my_keys[i] & their_keys[j]
    )
    for _, i, j in near:
        if i not in pairs and j not in pairs.values():
            pairs[i] = j
    return pairs


def _label(job: _Job, keys: set[str], count: Counter[str]) -> str:
    """A job's name in a sentence: its own employer, or "Example Bank (2016 to 2020)" when
    several jobs share the name."""
    own = [n for n in job.names if norm_company(n) in keys and count[norm_company(n)] == 1]
    return own[0] if own else f"{job.names[0]} ({_span(job)})" if job.names else ""


def _span(job: _Job) -> str:
    return f"{job.start} to {job.end}"


def _claims(lines: list[str], vocabulary: list[str]) -> tuple[list[set[tuple[int, str]]], bool]:
    """Per line, its "N years" claims as (N, the skill it is about or ""). The skill is in the
    same clause, or a short clause right before it ("Kubernetes, 5 years"). Also whether the
    budget of clauses ran out."""
    budget, out = MAX_CLAIMS, []
    for line in lines:
        found: set[tuple[int, str]] = set()
        clauses = _CLAUSE.split(line) if budget > 0 and _YEARS.search(line) else []
        for n, clause in enumerate(clauses):
            numbers = [int(x) for x in _YEARS.findall(clause)]
            if not numbers or budget <= 0:
                continue
            budget -= 1
            about = [s for s in vocabulary if has_skill(s, clause)]
            if not about and n and len(clauses[n - 1].split()) <= 3:
                about = [s for s in vocabulary if has_skill(s, clauses[n - 1])]
            found |= {(k, s) for k in numbers for s in about or [""]}
        out.append(found)
    return out, budget <= 0


def _quote(line: str, skills: list[str], years: set[int]) -> str:
    """The line, or MAX_LINE characters of it around the claim, with "…" where it is cut."""
    if len(line) <= MAX_LINE:
        return line
    claim = next((m.start() for m in _YEARS.finditer(line) if int(m[1]) in years), None)
    names = [line.find(w) for s in skills if (w := written(s, line))]
    spot = claim if claim is not None else min(names, default=0)
    start = max(0, spot - 100)
    text = line[start : start + MAX_LINE - 2]
    return ("…" if start else "") + text + ("…" if start + len(text) < len(line) else "")


def _added(
    sent: list[str], vendor: list[str], proof: Callable[[str], ProofLevel], vocabulary: list[str]
) -> tuple[list[VendorResumeAddedLine], bool]:
    """Vendor lines with a skill the sent version never names, or an "N years" claim about a
    skill it never makes. Also whether a side was too long to read all its claims."""
    sent_text, vendor_text = "\n".join(sent), "\n".join(vendor)
    sent_norm = f" {norm(sent_text)} "
    new_skills = [
        s for s in vocabulary if has_skill(s, vendor_text) and not has_skill(s, sent_text)
    ]
    sent_claims, cut = _claims(sent, vocabulary)
    vendor_claims, vendor_cut = _claims(vendor, vocabulary)
    made = set().union(*sent_claims)
    added: list[VendorResumeAddedLine] = []
    for line, claims in dict(zip(vendor, vendor_claims, strict=True)).items():
        if len(added) == MAX_ADDED or f" {norm(line)} " in sent_norm:
            continue
        skills = [s for s in new_skills if has_skill(s, line)]
        claimed = claims - made
        if claimed and not skills:
            skills = list(dict.fromkeys(s for _, s in sorted(claimed) if s))
        if skills or claimed:
            levels: list[ProofLevel] = [proof(s) for s in skills] or ["none"]
            weakest = min(levels, key=_RANK.__getitem__)
            text = _quote(line, skills, {n for n, _ in claimed})
            added.append(VendorResumeAddedLine(text=text, skills=skills, evidence=weakest))
    return added, cut or vendor_cut


def _jobs_diff(
    sent: list[str], vendor: list[str], sent_cut: bool, vendor_cut: bool
) -> tuple[list[VendorResumeDateChange], list[str], list[str]]:
    """(dates changed, titles changed and jobs left out or added, the asks for the draft).
    A job with a name of its own is "left out" only when that name is nowhere in the vendor's
    copy. Nothing is "left out" when the vendor's copy was cut, and nothing "added" when the
    sent version was cut: the job may be in the part that was not read."""
    # shortcut: only the first MAX_JOBS jobs of each side are matched; resumes list far fewer.
    mine, theirs = _jobs(sent)[:MAX_JOBS], _jobs(vendor)[:MAX_JOBS]
    (my_keys, my_count), (their_keys, their_count) = _keys(mine), _keys(theirs)
    pairs = _match(mine, theirs)
    vendor_norm, sent_norm = f" {norm(' '.join(vendor))} ", f" {norm(' '.join(sent))} "
    dates, roles, asks = [], [], []
    for i, job in enumerate(mine):
        name = _label(job, my_keys[i], my_count)
        own = [n for n in job.names if my_count[norm_company(n)] == 1]
        if not name or i not in pairs:
            gone = not any(f" {norm(n)} " in vendor_norm for n in own)
            if name and not vendor_cut and gone:
                roles.append(f"{name} is in your resume but not in the vendor's copy.")
                asks.append(f"{name}: please keep this job, as in my resume.")
            continue
        found = theirs[pairs[i]]
        if not (_agree("start", job.start, found.start) and _agree("end", job.end, found.end)):
            employer = name if own else job.names[0]
            dates.append(
                VendorResumeDateChange(employer=employer, yours=_span(job), theirs=_span(found))
            )
            asks.append(f"{employer}: please keep my dates, {_span(job)}.")
        if job.title and found.title and norm(job.title) != norm(found.title):
            roles.append(f"{name}: the vendor's copy says {found.title}; yours says {job.title}.")
            asks.append(f"{name}: please keep my title, {job.title}.")
    for j, job in enumerate(theirs):
        # Only a real job line (a title and dates) whose own names the sent version never has,
        # or one more job at an employer the sent version lists fewer times.
        own = [n for n in job.names if their_count[norm_company(n)] == 1]
        new = not any(f" {norm(n)} " in sent_norm for n in own) if own else bool(job.names)
        if j not in pairs.values() and job.title and new and not sent_cut:
            name = _label(job, their_keys[j], their_count)
            roles.append(f"The vendor's copy lists {name}; your resume does not.")
            asks.append(f"{name}: please remove this job.")
    return dates[:MAX_ADDED], roles[:MAX_ADDED], asks


def compare(
    sent: list[str],
    vendor: list[str],
    proof: Callable[[str], ProofLevel],
    vocabulary: list[str],
) -> VendorResumeDiff:
    sent, sent_cut = _cut(sent)
    vendor, vendor_cut = _cut(vendor)
    added, claims_cut = _added(sent, vendor, proof, vocabulary)
    if sent_cut or claims_cut:
        added = []  # a skill may be in the part of the sent version that was not read
    dates, roles, asks = _jobs_diff(sent, vendor, sent_cut, vendor_cut)
    asks = ([f'"{a.text}": please remove it.' for a in added] + asks)[:MAX_ADDED]
    draft = None
    if asks:
        draft = (
            f"Hi {GAP.format('name')},\n\nThanks for sharing the resume you will submit. Please"
            " remove or correct these lines before it goes to the client:\n\n"
            + "\n".join(f"- {ask}" for ask in asks)
            + "\n\nThey are not in my resume as written. Please send me the corrected copy before"
            f" you submit it.\n\nThank you,\n{GAP.format('your name')}"
        )
    partial = sent_cut or vendor_cut or claims_cut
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
    )
    return VendorResumeCheckOut(version_id=version_id, **diff.model_dump())

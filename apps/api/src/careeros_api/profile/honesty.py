"""Honesty guard on the person's own files. It only warns: a file is never changed or refused.

Hidden text (white, tiny or hidden words) is a red flag to recruiters and screening tools, and
dates that differ between two versions of the same job look like a lie when both reach a vendor.
Computed when asked, from the stored files, so nothing new is stored. Only the newest upload is
checked (older ones cannot be deleted yet, and a fixed file must clear the warning), and its
dates are compared with the approved versions, the files that may already be with recruiters.
"""

import io
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import anyio
import docx
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from psycopg_pool import AsyncConnectionPool
from pypdf import PageObject, PdfReader

from careeros_api.identity import Principal
from careeros_api.jobs.requisitions import norm_company
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import repo
from careeros_api.profile.resume_text import MAX_PAGES, PDF
from careeros_api.profile.schemas import (
    DateCheckKind,
    ResumeDateCheck,
    ResumeDateChecksOut,
    ResumeWarning,
)
from careeros_api.tailor import repo as tailor_repo
from careeros_api.tailor import service as tailor_service
from careeros_api.tailor.drafting import _is_heading, clean, locked_lines, role_lines, sections

SAMPLE = 60
TINY_PT = 4
# shortcut: only the newest approved versions are compared; keep a stored summary if people
# approve many more.
MAX_VERSIONS = 20
# A background that makes white words readable: any fill or highlight other than white or none.
_NO_FILL = {"", "auto", "none", "ffffff", "white"}
_FILLS = (
    "w:rPr/w:shd/@w:fill | w:rPr/w:highlight/@w:val | ancestor::w:p/w:pPr/w:shd/@w:fill"
    " | ancestor::w:tc/w:tcPr/w:shd/@w:fill"
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?=\s*\d{4})"
# The pieces of a date range: "Jan 2021", "06/2018", "2021", "Present".
_DATE = re.compile(
    rf"\b{_MONTH}|\b\d{{1,2}}/(?=\d{{4}})|(?<![\d.,$])(?:19[5-9]\d|20\d\d)(?![\d,%])"
    r"|\b(?:present|current|now|today|till date|to date)\b",
    re.IGNORECASE,
)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
# One end of a range: an optional month (a word or "06/") and a year, or "present".
_END = re.compile(
    r"(?:\b([a-z]{3})[a-z]*\.?\s*|\b(\d{1,2})/)?((?:19[5-9]|20\d)\d)\b"
    r"|\b(?:present|current|now|today|till date|to date)\b",
    re.IGNORECASE,
)
type End = tuple[int, int | None] | str
# shortcut: one bar for everyone (the book's P12 names none); make it a setting if people ask.
GAP_MONTHS = 6
MAX_NOTES = 20
# shortcut: only the first lines are date-checked (finding jobs is quadratic in lines); a resume
# longer than this is rare, and a longer one still gets its first jobs checked.
MAX_DATE_LINES = 400
# Dated parts under these headings are schooling or papers, not jobs.
_NOT_JOBS = re.compile(r"educat|academ|certif|licen[cs]|training|course|award|publication", re.I)


async def resume_warnings(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> list[ResumeWarning]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        newest = await repo.newest_resume(conn, who.workspace_id, who.user_id)
        if newest is None:  # nothing to check, and a read never makes a data key
            return []
        dek = await crypto.data_key(conn, kek, who.user_id)
        versions = await tailor_repo.versions(conn, who.user_id, None, MAX_VERSIONS)

    def opened(column: str, row_id: UUID, sealed: bytes | None, plain: bytes) -> bytes:
        return _opened(dek, who, column, row_id, sealed, plain)

    r = newest
    body = opened("body", r["id"], r["body_enc"], r["body"] or b"")
    out = [
        ResumeWarning(kind="hidden_text", resume_id=r["id"], message=message)
        for message in await anyio.to_thread.run_sync(hidden_text, body, r["content_type"])
    ]
    text = opened("text", r["id"], r["text_enc"], (r["text"] or "").encode()).decode()
    docs = [(f"'{r['filename']}'", text.split("\n"))]
    for v in versions:
        document = await tailor_service.get_document(pool, kek, who, v["id"])
        name = f"the version for {v['job_title']}" + (f" at {v['company']}" if v["company"] else "")
        docs.append((name, [line.text for line in document.lines]))
    out += [
        ResumeWarning(kind="dates_differ", resume_id=None, message=m) for m in date_warnings(docs)
    ]
    return out


async def resume_date_checks(
    pool: AsyncConnectionPool, kek: Kek, who: Principal
) -> ResumeDateChecksOut:
    """CO-PARSE-04 on the newest upload, the file the person is about to send."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        r = await repo.newest_resume(conn, who.workspace_id, who.user_id)
        if r is None:  # nothing to check, and a read never makes a data key
            return ResumeDateChecksOut(items=[], more=0)
        dek = await crypto.data_key(conn, kek, who.user_id)
    text = _opened(dek, who, "text", r["id"], r["text_enc"], (r["text"] or "").encode())
    return await anyio.to_thread.run_sync(checked, text.decode().split("\n"), today())


def today() -> date:
    """A month is "after this month" only once it has begun everywhere (UTC+14), so nobody's new
    month is flagged for the few hours before the server's own date catches up."""
    return (datetime.now(UTC) + timedelta(hours=14)).date()


def checked(lines: list[str], today: date) -> ResumeDateChecksOut:
    """Blocking. At most MAX_NOTES notes; the rest is only counted."""
    found = sorted(date_checks(lines[:MAX_DATE_LINES], today), key=lambda c: min(c.lines))
    return ResumeDateChecksOut(items=found[:MAX_NOTES], more=max(0, len(found) - MAX_NOTES))


def _opened(
    dek: bytes, who: Principal, column: str, row_id: UUID, sealed: bytes | None, plain: bytes
) -> bytes:
    if sealed is None:  # a row from before encryption
        return plain
    ad = crypto.bound_to("resumes", column, who.workspace_id, who.user_id, row_id)
    return crypto.unseal(dek, sealed, ad)


def hidden_text(body: bytes, kind: str) -> list[str]:
    """Blocking. A file that cannot be read again gives no warnings (it was read at upload)."""
    try:
        return _pdf_hidden(body) if kind == PDF else _docx_hidden(body)
    except Exception:  # untrusted file: never a crash
        return []


def date_warnings(docs: list[tuple[str, list[str]]]) -> list[str]:
    """One warning per job line whose dates differ between two files. Jobs match only when the
    line without its dates is the same after norm_company; nothing is guessed. Dates are
    compared as dates: "Jan 2019", "January 2019" and "01/2019" agree, and so does "2019"."""
    seen: dict[str, list[tuple[list[End], str, str, str]]] = {}
    out, warned = [], set()
    for label, lines in docs:
        for key, (name, span) in _roles(lines).items():
            ends, earlier = _ends(span), seen.setdefault(key, [])
            clash = next((e for e in earlier if not _agree(e[0], ends)), None)
            if clash and key not in warned:
                warned.add(key)
                out.append(f"{clash[1]}: {clash[2]} in {clash[3]}, {span} in {label}.")
            earlier.append((ends, name, span, label))
    return out


def _ends(span: str) -> list[End]:
    """'Jan 2019 - Present' -> [(2019, 1), 'present']; a month left out is None."""
    out: list[End] = []
    for m in _END.finditer(span):
        word, number, year = (m[1] or "").casefold(), m[2], m[3]
        month = _MONTHS.index(word) + 1 if word in _MONTHS else int(number) if number else None
        month = month if month is not None and 1 <= month <= 12 else None  # "13/2020": no month
        out.append((int(year), month) if year else "present")
    return out


def _agree(a: list[End], b: list[End]) -> bool:
    def same(x: End, y: End) -> bool:
        if isinstance(x, str) or isinstance(y, str):
            return x == y
        return x[0] == y[0] and (x[1] == y[1] or None in (x[1], y[1]))

    return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))


def _roles(lines: list[str]) -> dict[str, tuple[str, str]]:
    """norm key -> (the job line without its dates, the dates as written), for jobs found once."""
    found = [(key, (name, span)) for key, name, span, _, _ in _dated(lines) if key]
    counts = Counter(key for key, _ in found)
    return {key: role for key, role in found if counts[key] == 1}


def _dated(lines: list[str]) -> list[tuple[str, str, str, int, bool]]:
    """(norm key, the part without its dates, the dates as written, its first line, is it a job)
    per dated part. A part under an Education or Certifications heading is not a job."""
    under, heading = [], ""
    for line in lines:
        heading = line if _is_heading(line) else heading
        under.append(heading)
    found, parts, locked = [], sections(lines), locked_lines(lines)
    for part in sorted(set(parts) - {0}):
        text = " ".join(lines[n - 1] for n in role_lines(lines, part, parts, locked))
        dates = list(_DATE.finditer(text))
        if not dates:
            continue
        start, end = dates[0].start(), dates[-1].end()
        rest = text[:start] + " " + text[end:]
        name = " ".join(rest.split()).strip(" ,|(-\u2013\u2014")
        job = not _NOT_JOBS.search(under[part - 1])
        found.append((norm_company(rest), name, text[start:end], part, job))
    return found


def date_checks(lines: list[str], today: date) -> list[ResumeDateCheck]:
    """CO-PARSE-04 on one resume: an end before its start, a date after this month, years with no
    month, two jobs sharing two or more months, and more than GAP_MONTHS months with no job."""
    now = today.year * 12 + today.month - 1
    out: list[ResumeDateCheck] = []
    timed: list[tuple[int, int, str, int]] = []  # (first month, last month, job, line)
    for _, name, span, line, job in _dated(lines):
        if not job:
            continue
        ends = _ends(span)
        first, last = ends[0], ends[-1]
        start, end = _month(first, now), _month(last, now)
        if len(ends) > 1 and not isinstance(last, str) and _before(last, first, now):
            said = f"it ends ({_said(last)}) before it starts ({_said(first)}). Check the order."
            out.append(_check("end_before_start", [line], f"{name}: {said}"))
        if any(_after(e, now) for e in ends):
            out.append(_check("future", [line], f"{name}: {span} is after this month. Check it."))
        if start is None or end is None:
            months = "Vendors often ask for months; add them if you know them."
            out.append(_check("no_month", [line], f"{name}: only years ({span}). {months}"))
        elif start <= end:
            timed.append((start, end, name, line))
    timed.sort(key=lambda t: (t[0], t[3]))  # by start, then by line: never by the name's letters
    return out + _overlaps(timed) + _gaps(timed)


def _overlaps(timed: list[tuple[int, int, str, int]]) -> list[ResumeDateCheck]:
    out = []
    for i, (s1, e1, n1, l1) in enumerate(timed):
        for s2, e2, n2, l2 in timed[i + 1 :]:
            # One shared month is an ordinary job change; a job listed twice is not two jobs.
            if n1 != n2 and min(e1, e2) - max(s1, s2) + 1 >= 2:
                span = f"{_name(max(s1, s2))} to {_name(min(e1, e2))}"
                note = "Two contracts at once can be right; check it is what you mean."
                out.append(
                    _check(
                        "overlap", sorted([l1, l2]), f"{n1} and {n2} overlap from {span}. {note}"
                    )
                )
    return out


def _gaps(timed: list[tuple[int, int, str, int]]) -> list[ResumeDateCheck]:
    out, reach = [], None  # reach: the latest end so far, its job and line
    for start, end, name, line in timed:
        if reach is not None and (empty := start - reach[0] - 1) > GAP_MONTHS:
            between = f"{reach[1]} (ended {_name(reach[0])}) and {name} (started {_name(start)})"
            note = "Many careers have breaks; this note is only for you."
            out.append(_check("gap", [reach[2], line], f"{empty} months between {between}. {note}"))
        if reach is None or end > reach[0]:
            reach = (end, name, line)
    return out


def _check(kind: DateCheckKind, lines: list[int], message: str) -> ResumeDateCheck:
    return ResumeDateCheck(kind=kind, lines=lines, message=message)


def _before(a: End, b: End, now: int) -> bool:
    """a is surely before b: by month when both name one, else by year."""
    x, y = _month(a, now), _month(b, now)
    return x < y if x is not None and y is not None else _year(a, now) < _year(b, now)


def _after(e: End, now: int) -> bool:
    return not isinstance(e, str) and e[0] * 12 + (e[1] or 1) - 1 > now


def _month(end: End, now: int) -> int | None:
    """Months since year 0; "present" is this month; a year with no month is None."""
    if isinstance(end, str):
        return now
    return None if end[1] is None else end[0] * 12 + end[1] - 1


def _year(end: End, now: int) -> int:
    return now // 12 if isinstance(end, str) else end[0]


def _name(month: int) -> str:
    return f"{_MONTHS[month % 12].title()} {month // 12}"


def _said(end: End) -> str:
    if isinstance(end, str):
        return "present"
    return f"{_MONTHS[end[1] - 1].title()} {end[0]}" if end[1] else str(end[0])


def _docx_hidden(body: bytes) -> list[str]:
    """White, tiny or hidden runs, grouped by kind and by the part of the resume they are in.
    shortcut: only a run's own settings are read, not a style it inherits."""
    document = docx.Document(io.BytesIO(body))
    paragraphs = [Paragraph(p, document) for p in document.element.body.iter(qn("w:p"))]
    texts = [p.text for p in paragraphs]
    found: dict[tuple[str, str], list[str]] = {}
    for paragraph, part in zip(paragraphs, sections(texts), strict=True):
        where = texts[part - 1] if part else "the top"
        for run in (r for r in paragraph.runs if r.text.strip()):
            for label in _run_problems(run):
                found.setdefault((label, where), []).append(run.text)
    return [
        _say(words, f"in {label} in '{_short(where)}'") for (label, where), words in found.items()
    ]


def _run_problems(run: Run) -> list[str]:
    font, out = run.font, []
    rgb = font.color.rgb if font.color.type is not None else None
    if rgb is not None and min(rgb) >= 0xF0 and not _on_a_fill(run):
        out.append("white text")
    if font.size is not None and font.size.pt < TINY_PT:
        out.append(f"tiny text (under {TINY_PT} pt)")
    if font.hidden:
        out.append("hidden text")
    return out


def _on_a_fill(run: Run) -> bool:
    return any(str(v).casefold() not in _NO_FILL for v in run._r.xpath(_FILLS))


def _pdf_hidden(body: bytes) -> list[str]:
    """Words drawn outside the page box. White words are not looked for: a white name on a dark
    header box is a common design, and pypdf cannot cheaply see the box behind the words."""
    out = []
    for number, page in enumerate(PdfReader(io.BytesIO(body)).pages[:MAX_PAGES], 1):
        if outside := _off_the_page(page):
            out.append(_say(outside, f"outside the page on page {number}"))
    return out


def _off_the_page(page: PageObject) -> list[str]:
    box, outside = page.mediabox, []

    def visit(text: str, cm: list[float], tm: list[float], *_: object) -> None:
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
        if text.strip() and not (box.left <= x <= box.right and box.bottom <= y <= box.top):
            outside.append(text)

    page.extract_text(visitor_text=visit)
    return outside


def _say(parts: list[str], what: str) -> str:
    words = " ".join(parts).split()
    return f'{len(words)} words {what}: "{_short(" ".join(words))}"'


def _short(text: str) -> str:
    return " ".join(clean(text).replace('"', "'").split())[:SAMPLE]

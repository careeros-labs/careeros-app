"""Applications from the person's own spreadsheet (.csv or .xlsx): read the rows, guess the columns,
and say for each row what would be created or why it is skipped; then create only the rows the
person confirmed. No link is ever opened. Every cell is data, never instructions.
Ported from careeros careeros/applications/excel_import.py (preview first, header names, limits)."""

import csv
import io
import zipfile
import zlib
from collections.abc import Iterable, Iterator, Sequence
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from typing import Any, get_args
from uuid import uuid7

import anyio.to_thread
from openpyxl import load_workbook
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import repo, service
from careeros_api.applications.schemas import (
    IMPORT_MAX_ROWS,
    ApplicationImportIn,
    ApplicationImportMapping,
    ApplicationImportOut,
    ApplicationImportPreviewOut,
    ApplicationImportRowOut,
    ApplicationStage,
    ImportField,
    ImportSkipReason,
)
from careeros_api.identity import Principal
from careeros_api.jobs import capture
from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import MAX_URL, RawJob
from careeros_api.platform import crypto
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import (
    AppError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    UrlNotAllowedError,
)
from careeros_api.platform.zipguard import checked_members

MAX_FILE = 2_000_000
# CO-PROF-06: the whole LinkedIn "Get a copy of your data" archive; only its two job files are
# read, each within MAX_FILE. The rest (messages, connections) is never opened.
MAX_ZIP = 50_000_000
# A 2,000-row tracker unpacks to a few MB; more is a "zip bomb" and is refused unread.
MAX_XLSX_UNPACKED, MAX_XLSX_MEMBER = 20_000_000, 10_000_000
_XLSX_MAX_LINES, _XLSX_MAX_COLUMNS = IMPORT_MAX_ROWS + 50, 100
# Jobs made for imported rows without a link.
IMPORT_SOURCE = "import"
SHORT, NOTES = 300, 2000
# Excel runs a cell that starts with = + - @ as a formula; imported text loses these.
_FORMULA_START = "=+-@ "
# Header names we know, compared in lower case with _ - . read as spaces.
_HEADERS: dict[ImportField, tuple[str, ...]] = {
    "company": ("company", "company name", "employer", "organization", "organisation"),
    "title": ("title", "job title", "role", "position", "position title", "job", "job role"),
    "link": ("link", "url", "job link", "job url", "posting", "posting url", "job posting"),
    "stage": ("stage", "status", "application status"),
    "applied_on": (
        "applied",
        "applied on",
        "date applied",
        "applied date",
        "application date",
        "date",
    ),
    "notes": ("notes", "note", "comments", "comment"),
}
_STAGES: dict[str, ApplicationStage] = {s.replace("_", " "): s for s in get_args(ApplicationStage)}
# First match wins, so "offer declined" is a rejection, not an offer.
_STAGE_WORDS: tuple[tuple[str, ApplicationStage], ...] = (
    ("withdr", "withdrawn"),
    ("reject", "rejected"),
    ("declin", "rejected"),
    ("ghost", "ghosted"),
    ("no response", "ghosted"),
    ("accept", "accepted"),
    ("negotia", "negotiating"),
    ("offer", "offer"),
    ("interview", "interview"),
    ("assess", "assessment"),
    ("screen", "screening"),
    ("vendor", "submitted_by_vendor"),
    ("wishlist", "saved"),
)
# Slashes are read month first, as US sites and LinkedIn write them: "12/5/24, 10:31 AM".
_MONTH_FIRST = ("%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m/%d/%y, %I:%M %p", "%m/%d/%Y, %I:%M %p")
_DATE_FORMATS = (*_MONTH_FIRST, "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y")
# LinkedIn's "Download your data" -> Job Applications. Its contact, resume and question columns
# match no field, so they are never read.
_LINKEDIN = {"application date", "company name", "job title", "job url"}
_ZIP_HEAD = ["Application Date", "Company Name", "Job Title", "Job Url", "Status"]
# (file name inside the archive, status for its rows, the name of its date column)
_ZIP_FILES = (
    ("job applications.csv", "applied", "application date"),
    ("saved jobs.csv", "saved", ""),
)


def text(value: object, size: int = SHORT) -> str:
    """One clean line: single spaces, no formula start, at most `size` characters."""
    if value is None:
        return ""
    return " ".join(str(value).split()).lstrip(_FORMULA_START)[:size]


async def preview_import(
    pool: AsyncConnectionPool,
    who: Principal,
    name: str,
    data: bytes,
    chosen: dict[ImportField, str | None],
) -> ApplicationImportPreviewOut:
    """What importing this spreadsheet would do, row by row. Saves nothing."""
    found = await anyio.to_thread.run_sync(read_rows, name, data)  # parsing is slow work
    headers = [text(cell) for cell in found[0][1]] if found else []
    where = columns(headers, chosen)
    rows = []
    month_first = False
    for line, cells in found[1:]:
        picked: dict[str, Any] = {
            f: cells[i] if i is not None and i < len(cells) else None for f, i in where.items()
        }
        row = draft(line, picked, stage_of(picked["stage"]))
        month_first = month_first or (row.applied_on is not None and _month_first(picked))
        rows.append(row)
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _mark_repeats(conn, who, rows)
    return ApplicationImportPreviewOut(
        format="linkedin" if set(map(_header_name, headers)) >= _LINKEDIN else "spreadsheet",
        month_first_dates=month_first,
        headers=headers,
        mapping=ApplicationImportMapping(
            **{f: None if i is None else headers[i] for f, i in where.items()}
        ),
        rows=rows,
    )


async def import_rows(
    pool: AsyncConnectionPool, kek: Kek, who: Principal, body: ApplicationImportIn
) -> ApplicationImportOut:
    """Creates the confirmed rows, checked again; a row already tracked is skipped, so sending the
    same rows twice creates nothing new. All rows or none."""
    rows = [draft(n, row.model_dump(), row.stage) for n, row in enumerate(body.rows, start=1)]
    created = 0
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await _mark_repeats(conn, who, rows)
        dek = await crypto.data_key(conn, kek, who.user_id)
        for row in rows:
            if row.action == "create" and await _create_imported(conn, who, dek, row):
                created += 1
    return ApplicationImportOut(created=created, skipped=len(rows) - created)


async def _mark_repeats(
    conn: AsyncConnection, who: Principal, rows: list[ApplicationImportRowOut]
) -> None:
    tracked = await repo.export_rows(conn, who.workspace_id)
    links = {r[key] for r in tracked for key in ("job_url", "job_apply_url") if r[key]}
    names = {name_key(r["company_name"] or "", r["job_title"]) for r in tracked}
    mark_repeats(rows, links, names)


async def _create_imported(
    conn: AsyncConnection, who: Principal, dek: bytes, row: ApplicationImportRowOut
) -> bool:
    """The job (a public one with this link, an earlier private one, or a new private one; the
    link is never opened) and its application. False when the job was already tracked."""
    workspace_id = who.workspace_id
    if row.link:
        key, source = capture.source_job_id(workspace_id, row.link), jobs_repo.CAPTURE_SOURCE
        job_id = await jobs_repo.public_job_with_link(conn, [row.link])
    else:
        name = "\x1f".join(name_key(row.company, row.title))
        key, source = sha256(f"{workspace_id}\x1f{name}".encode()).hexdigest(), IMPORT_SOURCE
        job_id = None
    # shortcut: one advisory lock per row until the import ends (at most 2,000); import in
    # batches if Postgres ever reports "out of shared memory" here.
    job_id = job_id or await jobs_repo.captured_job(conn, workspace_id, key, source)
    if job_id is None:
        job = RawJob(source_job_id=key, title=row.title, url=row.link or "", text="")
        given = {"value": row.company, "quote": row.company, "source": "source_field"}
        facts = to_facts(job) | {"company_as_given": given | {"confidence": 1.0}}
        job_id = await jobs_repo.add_private_job(
            conn, workspace_id, who.user_id, job, facts, {"kind": "imported"}, source=source
        )
    applied_at = (
        datetime.combine(row.applied_on, time(), UTC)
        if row.applied_on and row.stage != "saved"
        else None
    )
    application_id, created = await repo.create(
        conn, workspace_id, who.user_id, job_id, row.stage, applied_at, imported=True
    )
    if created and row.notes:
        event_id = uuid7()
        sealed = crypto.seal(dek, row.notes.encode(), service.note_ad(who, who.user_id, event_id))
        await repo.add_event(
            conn,
            {
                "id": event_id,
                "workspace_id": workspace_id,
                "application_id": application_id,
                "type": "note",
                "note_enc": sealed,
                "data": repo.IMPORTED,
                "idempotency_key": None,
            },
        )
    return created


def read_rows(name: str, data: bytes) -> list[tuple[int, list[Any]]]:
    """(line, cells) for every row with a value; the first one is the header row. 415 for a file
    that is not a readable .csv or .xlsx, 413 when it is over 2 MB or has more than 2,000 rows."""
    kind = name.casefold().rsplit(".", 1)[-1]
    if len(data) > (MAX_ZIP if kind == "zip" else MAX_FILE):
        raise PayloadTooLargeError(limit=MAX_ZIP if kind == "zip" else MAX_FILE)
    if kind == "zip" and data.startswith(b"PK\x03\x04"):
        rows: Iterable[Sequence[Any]] = _linkedin_zip(data)
    elif kind == "xlsx" and data.startswith(b"PK\x03\x04"):
        rows = _xlsx(data)
    elif kind == "csv" and b"\0" not in data:
        rows = _csv(data)
    else:
        raise UnsupportedMediaTypeError
    out: list[tuple[int, list[Any]]] = []
    try:
        for line, cells in enumerate(rows, start=1):
            if any(text(cell) for cell in cells):
                out.append((line, list(cells)))
            if len(out) > IMPORT_MAX_ROWS + 1:
                raise PayloadTooLargeError(limit=IMPORT_MAX_ROWS)
    # The zip errors: a damaged, encrypted or oddly packed LinkedIn archive is not readable.
    except (csv.Error, zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error) as err:
        raise UnsupportedMediaTypeError from err
    return out


def _linkedin_zip(data: bytes) -> Iterator[list[str]]:
    """The LinkedIn archive's Job Applications and Saved Jobs files as one table (_ZIP_HEAD):
    a saved job gets status "saved" and no date. 415 when neither file is in the archive."""
    members = checked_members(data, MAX_ZIP)
    if members is None:
        raise UnsupportedMediaTypeError
    by_name = {m.filename.rsplit("/", 1)[-1].casefold(): m for m in members}
    found = [(by_name[f], status, when) for f, status, when in _ZIP_FILES if f in by_name]
    if not found:
        raise UnsupportedMediaTypeError(reason="no Job Applications or Saved Jobs file inside")
    if any(m.file_size > MAX_FILE for m, _, _ in found):
        raise PayloadTooLargeError(limit=MAX_FILE)
    yield _ZIP_HEAD
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member, status, when in found:
            rows = _csv(archive.read(member))
            names = [_header_name(text(cell)) for cell in next(rows, [])]
            wanted = (when, "company name", "job title", "job url")
            where = [names.index(n) if n in names else None for n in wanted]
            for cells in rows:
                yield [
                    *(cells[i] if i is not None and i < len(cells) else "" for i in where),
                    status,
                ]


def _xlsx(data: bytes) -> Iterator[Sequence[Any]]:
    if checked_members(data, MAX_XLSX_UNPACKED, MAX_XLSX_MEMBER) is None:
        raise UnsupportedMediaTypeError
    try:
        # data_only: the values Excel saved, never the formulas
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            # shortcut: only the first sheet is read; look through every sheet if people ask.
            rows = book.worksheets[0].iter_rows(
                max_row=_XLSX_MAX_LINES + 1, max_col=_XLSX_MAX_COLUMNS, values_only=True
            )
            # Empty rows count here, so millions of blank rows stop at once.
            for line, row in enumerate(rows, start=1):
                if line > _XLSX_MAX_LINES:
                    raise PayloadTooLargeError(limit=IMPORT_MAX_ROWS)
                yield row
        finally:
            book.close()
    except AppError:
        raise
    except Exception as err:  # openpyxl raises many kinds for a broken or non-Excel file
        raise UnsupportedMediaTypeError from err


def _csv(data: bytes) -> Iterator[list[str]]:
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:  # Excel on Windows saves CSV in its own code page
        decoded = data.decode("cp1252", errors="replace")
    # Excel in many countries separates with ; and some tools with a tab.
    first = decoded.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    return csv.reader(io.StringIO(decoded, newline=""), delimiter=delimiter)


def columns(
    headers: list[str], chosen: dict[ImportField, str | None]
) -> dict[ImportField, int | None]:
    """field -> column index. A chosen header wins ("-" or a header not in the file = no column;
    a cleaned header is never "-", as its leading - is dropped); else the first known name."""
    names = [_header_name(h) for h in headers]
    out: dict[ImportField, int | None] = {}
    for field, known in _HEADERS.items():
        pick = chosen.get(field)
        if pick is not None:
            out[field] = headers.index(pick) if pick in headers else None
        else:
            out[field] = next((i for i, n in enumerate(names) if n in known), None)
    return out


def _header_name(header: str) -> str:
    return " ".join(header.casefold().replace("_", " ").replace("-", " ").replace(".", " ").split())


def stage_of(value: object) -> ApplicationStage:
    """The tracker stage a status cell names; empty or unknown text is "applied"."""
    words = " ".join(text(value).casefold().replace("_", " ").split())
    if words in _STAGES:
        return _STAGES[words]
    return next((stage for part, stage in _STAGE_WORDS if part in words), "applied")


def applied_on(value: object, today: date) -> date | None:
    """A real past date, or None for an empty cell. ValueError for anything else."""
    if isinstance(value, datetime):
        found = value.date()
    elif isinstance(value, date):
        found = value
    elif not (cell := text(value)):
        return None
    else:
        found = _parse_date(cell)[0]
    if found > today + timedelta(days=1):
        raise ValueError("a date in the future")
    return found


def _parse_date(cell: str) -> tuple[date, str]:
    """The date and how it was written: "iso" or the strptime shape that read it."""
    try:
        return datetime.fromisoformat(cell).date(), "iso"
    except ValueError:
        pass
    for shape in _DATE_FORMATS:
        try:
            return datetime.strptime(cell, shape).replace(tzinfo=UTC).date(), shape
        except ValueError:
            continue
    raise ValueError("not a date")


def _month_first(cells: dict[str, Any]) -> bool:
    """True when the row's applied date is text written month first. An Excel date cell is a real
    date, never read month first."""
    cell = cells.get("applied_on")
    try:
        return isinstance(cell, str) and _parse_date(text(cell))[1] in _MONTH_FIRST
    except ValueError:
        return False


def draft(line: int, cells: dict[str, Any], stage: ApplicationStage) -> ApplicationImportRowOut:
    """One row as it would be saved, or skipped with the first reason that applies."""
    row = ApplicationImportRowOut(
        line=line,
        action="create",
        reason=None,
        company=text(cells.get("company")),
        title=text(cells.get("title")),
        link=text(cells.get("link"), MAX_URL) or None,
        stage=stage,
        applied_on=None,
        notes=text(cells.get("notes"), NOTES) or None,
    )
    if not row.company or not row.title:
        return _skip(row, "no_company_or_title")
    try:
        row.link = capture.canonical_url(row.link) if row.link else None
    except UrlNotAllowedError:
        return _skip(row, "bad_link")
    try:
        row.applied_on = applied_on(cells.get("applied_on"), datetime.now(UTC).date())
    except ValueError:
        return _skip(row, "bad_date")
    return row


def name_key(company: str, title: str) -> tuple[str, str]:
    return " ".join(company.casefold().split()), " ".join(title.casefold().split())


def mark_repeats(
    rows: list[ApplicationImportRowOut],
    tracked_links: set[str],
    tracked_names: set[tuple[str, str]],
) -> None:
    """Skip a row whose link or company and title is already tracked or came earlier in the file."""
    links: set[str] = set()
    names: set[tuple[str, str]] = set()
    for row in rows:
        if row.action == "skip":
            continue
        name = name_key(row.company, row.title)
        if row.link in tracked_links or name in tracked_names:
            _skip(row, "already_tracked")
        elif row.link in links or name in names:
            _skip(row, "repeated_in_file")
        else:
            names.add(name)
            if row.link:
                links.add(row.link)


def _skip(row: ApplicationImportRowOut, reason: ImportSkipReason) -> ApplicationImportRowOut:
    row.action, row.reason = "skip", reason
    return row

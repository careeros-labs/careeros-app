"""Everything the person has as one Excel workbook: a dashboard, then one sheet per kind of record.

Times are real Excel dates in UTC, money is a number with its currency in the next columns, and
every text cell goes through safe_cell so Excel never runs it as a formula.
"""

import asyncio
import io
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, get_args

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications import ApplicationStage
from careeros_api.applications.repo import export_rows
from careeros_api.identity import Principal
from careeros_api.interviews.schemas import InterviewOut
from careeros_api.interviews.service import interviews
from careeros_api.jobs.saved.schemas import SavedSearchOut
from careeros_api.jobs.saved.service import list_searches
from careeros_api.jobs.schemas import TaxTerm
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.spreadsheet import safe_cell
from careeros_api.sources.schemas import SourceHealth
from careeros_api.sources.service import source_health

# Per direction (upcoming and past): far more rounds than one job search has.
MAX_ROUNDS = 5000
Row = Sequence[object]
Sheet = tuple[str, Row, list[Row]]

APPLICATIONS = (
    "Job title",
    "Company",
    "Stage",
    "Saved at (UTC)",
    "Applied at (UTC)",
    "Last change (UTC)",
    "Workplace",
    "Pay from",
    "Pay to",
    "Currency",
    "Pay per",
    "Tax terms",
    "Job link",
    "Apply link",
    "Source",
    "Posted at (UTC)",
    "Employment type",
    "Place",
    "Resume version",
    "Job description",
)
# Excel holds at most 32,767 characters in one cell.
CELL_LIMIT = 32_767
CUT_NOTE = " (cut: a cell holds 32,767 characters; the job page has it all)"
ROUNDS = (
    "Job title",
    "Company",
    "Round",
    "Format",
    "Starts (UTC)",
    "Ends (UTC)",
    "Their time zone",
    "Result",
    "With whom",
    "Location",
    "Meeting link",
    "Notes",
)
SEARCHES = (
    "Name",
    "Search words",
    "Location",
    "Workplace",
    "Employment type",
    "Tax terms",
    "Level",
    "Posted within (days)",
    "Alerts",
    "How often",
    "Fast lane",
    "Created (UTC)",
)
SOURCES = (
    "Company",
    "Reader",
    "Board link",
    "Tier",
    "Status",
    "Last good read (UTC)",
    "Next read (UTC)",
    "Jobs",
    "New today",
    "Problem",
    "Failed reads in a row",
)
_BOLD = Font(bold=True)


async def workbook(pool: AsyncConnectionPool, kek: Kek, who: Principal, now: datetime) -> bytes:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        applications = await export_rows(conn, who.workspace_id)
    upcoming = await interviews(pool, kek, who, True, MAX_ROUNDS)
    past = await interviews(pool, kek, who, False, MAX_ROUNDS)
    rounds = sorted(upcoming.items + past.items, key=lambda r: (r.starts_at, r.id))
    sheets: list[Sheet] = [
        ("Dashboard", ("What", "Count"), list(dashboard(applications, now))),
        ("Applications", APPLICATIONS, [_application(row) for row in applications]),
        ("Interview rounds", ROUNDS, [_round(r) for r in rounds]),
        ("Saved searches", SEARCHES, [_search(s) for s in await list_searches(pool, who)]),
        ("Job sources", SOURCES, [_source(s) for s in await source_health(pool, who)]),
    ]
    # shortcut: the whole file is built in memory; switch to openpyxl's write-only mode if
    # workbooks grow past a few MB.
    return await asyncio.to_thread(_build, sheets)


def dashboard(applications: list[dict[str, Any]], now: datetime) -> list[tuple[str, int]]:
    """Counts by stage and by tax term, and how many were applied to since Monday (UTC)."""
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    stages = Counter(row["stage"] for row in applications)
    terms = Counter(term for row in applications for term in _terms(row))
    return [
        ("Applications", len(applications)),
        (
            "Applied this week (from Monday, UTC)",
            sum(1 for row in applications if row["applied_at"] and row["applied_at"] >= monday),
        ),
        *((f"Stage: {_label(stage)}", stages[stage]) for stage in get_args(ApplicationStage)),
        *((f"Tax term: {term}", terms[term]) for term in get_args(TaxTerm)),
        ("Tax term: not stated", sum(1 for row in applications if not _terms(row))),
    ]


def _application(row: dict[str, Any]) -> Row:
    pay = row["job_pay"] if isinstance(row["job_pay"], dict) else {}
    return (
        row["job_title"],
        row["company_name"],
        _label(row["stage"]),
        row["created_at"],
        row["applied_at"],
        row["stage_changed_at"],
        _known(row["job_workplace"]),
        _money(pay.get("min")),
        _money(pay.get("max")),
        _known(pay.get("currency")),
        _known(pay.get("period")),
        ", ".join(_terms(row)),
        row["job_url"],
        row["job_apply_url"],
        row["job_source"],
        row["job_posted_at"],
        _listed(row["job_employment"]),
        _listed(row["job_location"]),
        f"{row['resume_status']} {row['resume_at']:%Y-%m-%d}" if row["resume_status"] else None,
        _whole_or_cut(row["job_text"]),
    )


def _listed(value: object) -> str | None:
    """A fact that is one word or a list ("contract"; ["Dallas, TX", "Remote"]); never "unknown"."""
    items = value if isinstance(value, list) else [value]
    shown = [str(item) for item in items if item not in (None, "unknown")]
    return "; ".join(shown) or None


def _whole_or_cut(text: str | None) -> str | None:
    # One character less: safe_cell may still put a ' before a text that starts with = + - @.
    room = CELL_LIMIT - 1
    if text is None or len(text) <= room:
        return text
    return text[: room - len(CUT_NOTE)].rstrip() + CUT_NOTE


def _round(r: InterviewOut) -> Row:
    return (
        r.job.title,
        r.job.company_name,
        _label(r.round_type),
        r.format,
        r.starts_at,
        r.ends_at,
        r.other_tz,
        _label(r.outcome),
        r.with_whom,
        r.location,
        r.meeting_link,
        r.notes,
    )


def _search(s: SavedSearchOut) -> Row:
    f = s.filters
    return (
        s.name,
        f.q,
        f.location,
        ", ".join(f.workplace),
        ", ".join(f.employment_type),
        ", ".join(f.tax_terms),
        ", ".join(f.level),
        int(f.posted_within) if f.posted_within is not None else None,
        "Yes" if s.notify else "No",
        s.frequency,
        "Yes" if s.fast_lane else "No",
        s.created_at,
    )


def _source(s: SourceHealth) -> Row:
    return (
        s.company,
        s.reader,
        s.url,
        s.tier,
        s.status,
        s.last_read_at,
        s.next_read_at,
        s.jobs,
        s.jobs_today,
        s.last_error,
        s.fail_count,
    )


def _build(sheets: list[Sheet]) -> bytes:
    book = Workbook()
    book.remove(book.worksheets[0])
    for title, header, rows in sheets:
        sheet = book.create_sheet(title)
        sheet.append(header)
        for row in rows:
            sheet.append([_cell(value) for value in row])
        for cell in sheet[1]:
            cell.font = _BOLD
        sheet.freeze_panes = "A2"
        for column in sheet.iter_cols():
            for cell in column[1:]:
                if isinstance(cell.value, datetime):
                    cell.number_format = "yyyy-mm-dd hh:mm"
                elif isinstance(cell.value, Decimal):
                    cell.number_format = "#,##0.00"
            longest = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[column[0].column_letter].width = min(50, max(10, longest + 2))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _cell(value: object) -> object:
    if isinstance(value, str):
        return safe_cell(ILLEGAL_CHARACTERS_RE.sub("", value))  # openpyxl refuses control chars
    if isinstance(value, datetime):
        return value.astimezone(UTC).replace(tzinfo=None)  # Excel dates carry no time zone
    return value


def _terms(row: dict[str, Any]) -> list[str]:
    terms = row["job_tax_terms"]
    return terms if isinstance(terms, list) else []


def _label(code: str) -> str:
    return code.replace("_", " ").capitalize()


def _known(value: str | None) -> str | None:
    return None if value == "unknown" else value


def _money(value: object) -> Decimal | None:
    # str() first: a float straight into Decimal keeps its binary error (70.1 -> 70.0999...).
    return Decimal(str(value)) if value is not None else None

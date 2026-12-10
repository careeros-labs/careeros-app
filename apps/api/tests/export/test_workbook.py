"""Everything as one Excel workbook: the sheets, real dates and numbers, safe cells, your rows."""

import io
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.workbook import Workbook
from psycopg_pool import AsyncConnectionPool

from careeros_api.export.service import CELL_LIMIT, _cell, _whole_or_cut, dashboard
from tests.applications.test_export import private_job
from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.interviews.test_rounds import ROUND
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import approved, client_name, job, listed

pytestmark = pytest.mark.anyio

WORKBOOK = "/api/v1/export/workbook.xlsx"
SHEETS = ["Dashboard", "Applications", "Interview rounds", "Saved searches", "Job sources"]
APPLICATION_HEADER = [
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
]


def opened(client: TestClient) -> Workbook:
    response = client.get(WORKBOOK)
    assert response.status_code == 200, response.text
    return load_workbook(io.BytesIO(response.content))


def table(book: Workbook, sheet: str) -> list[list[Any]]:
    return [list(row) for row in book[sheet].iter_rows(values_only=True)]


def personal_cells(book: Workbook) -> str:
    """Every cell but Job sources: the boards we read are public, the same for everyone."""
    personal = [sheet for sheet in book if sheet.title != "Job sources"]
    return " ".join(str(value) for sheet in personal for row in sheet.values for value in row)


async def test_co_xls_01_workbook_has_every_sheet_with_real_dates_and_numbers(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        java = job_ids(client, marker)[2]
        app = client.post("/api/v1/applications", json={"job_id": java}).json()
        applied = move(client, app, "applied")
        made = client.post(f"/api/v1/applications/{app['id']}/rounds", json=ROUND)
        assert made.status_code == 201, made.text
        search = {"name": f"C2C Java {marker}", "filters": {"q": "java", "tax_terms": ["c2c"]}}
        assert client.post("/api/v1/saved-searches", json=search).status_code == 201
        response = client.get(WORKBOOK)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert response.headers["cache-control"] == "no-store"
    today = datetime.now(UTC).date().isoformat()
    assert response.headers["content-disposition"] == (
        f'attachment; filename="careeros-{today}.xlsx"'
    )
    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == SHEETS
    for sheet in book:
        assert sheet.freeze_panes == "A2", sheet.title
        assert all(cell.font.bold for cell in sheet[1]), sheet.title
        assert sheet.column_dimensions["A"].width >= 10, sheet.title

    applications = table(book, "Applications")
    assert applications[0] == APPLICATION_HEADER
    (row,) = [r for r in applications[1:] if r[0] == f"Java Developer {marker}"]
    applied_at = datetime.fromisoformat(str(applied["applied_at"])).astimezone(UTC)
    assert isinstance(row[4], datetime)
    assert abs(row[4] - applied_at.replace(tzinfo=None)) < timedelta(seconds=1)
    assert row[2:4] == ["Applied", row[3]]
    assert isinstance(row[3], datetime)
    assert row[6:12] == ["hybrid", 70, 85, "USD", "hour", "c2c, w2"]
    assert book["Applications"].cell(row=2, column=8).number_format == "#,##0.00"
    # CO-XLS-01: where the job came from, when it was posted, its type and place, and its text.
    assert row[14] == "lever"
    assert isinstance(row[15], datetime)
    assert row[16] == "contract"
    assert row[17] == "Dallas, TX"
    assert row[18] is None  # no tailored resume for this job
    assert row[19] == "Spring Boot. C2C or W2."

    rounds = table(book, "Interview rounds")
    assert rounds[0][:6] == [
        "Job title",
        "Company",
        "Round",
        "Format",
        "Starts (UTC)",
        "Ends (UTC)",
    ]
    (mine,) = [r for r in rounds[1:] if r[0] == f"Java Developer {marker}"]
    assert mine[2:6] == [
        "Vendor screen",
        "phone",
        datetime(2027, 3, 16, 15, 0),
        datetime(2027, 3, 16, 15, 30),
    ]
    assert ROUND["notes"] in mine

    searches = table(book, "Saved searches")
    assert searches[0][0] == "Name"
    assert any(r[0] == f"C2C Java {marker}" for r in searches[1:])
    assert table(book, "Job sources")[0][:3] == ["Company", "Reader", "Board link"]
    assert table(book, "Dashboard")[0] == ["What", "Count"]


def test_co_xls_01_dashboard_counts_stages_tax_terms_and_this_weeks_applications() -> None:
    wednesday = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    rows: list[dict[str, Any]] = [
        {"stage": "applied", "applied_at": wednesday - timedelta(days=2), "job_tax_terms": ["c2c"]},
        {"stage": "applied", "applied_at": wednesday - timedelta(days=3), "job_tax_terms": ["w2"]},
        {"stage": "saved", "applied_at": None, "job_tax_terms": None},
        {"stage": "interview", "applied_at": wednesday, "job_tax_terms": ["c2c", "w2"]},
    ]
    counts = dict(dashboard(rows, wednesday))
    assert counts["Applications"] == 4
    assert counts["Applied this week (from Monday, UTC)"] == 2  # Monday 7 Dec and Wednesday
    assert (counts["Stage: Applied"], counts["Stage: Saved"], counts["Stage: Interview"]) == (
        2,
        1,
        1,
    )
    assert counts["Stage: Offer"] == 0
    assert (counts["Tax term: c2c"], counts["Tax term: w2"], counts["Tax term: 1099"]) == (2, 2, 0)
    assert counts["Tax term: not stated"] == 1
    assert all(isinstance(count, int) for count in counts.values())


async def test_co_xls_01_excel_formulas_are_never_run(world: World, admin_db: str) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    evil = f'=HYPERLINK("https://evil.example","{marker}")'
    with signed_in_client("ravi@example.com") as client:
        job = private_job(admin_db, world.ravi.workspace_id, evil, "=cmd|' /C calc'!A0")
        app = client.post("/api/v1/applications", json={"job_id": job}).json()
        notes = {"notes": f"+1 call {marker}", "with_whom": "@Priya", "location": "-2 floor"}
        made = client.post(f"/api/v1/applications/{app['id']}/rounds", json={**ROUND, **notes})
        assert made.status_code == 201, made.text
        search = {"name": f"=1+1 {marker}", "filters": {}}
        assert client.post("/api/v1/saved-searches", json=search).status_code == 201
        book = opened(client)
    sheet = book["Applications"]
    (cell,) = [c for c in sheet["A"] if marker in str(c.value)]
    assert (cell.value, cell.data_type) == ("'" + evil, "s")
    assert sheet.cell(row=cell.row, column=2).value == "'=cmd|' /C calc'!A0"
    (round_row,) = [r for r in table(book, "Interview rounds") if marker in str(r[0])]
    assert {"'+1 call " + marker, "'@Priya", "'-2 floor"} <= set(round_row)
    assert f"'=1+1 {marker}" in [r[0] for r in table(book, "Saved searches")]
    assert not any(
        c.data_type == "f" for s in book for row in s.iter_rows() for c in row
    )  # no formula anywhere


async def test_h7_workbook_never_shows_another_workspaces_rows(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = ravi.post("/api/v1/applications", json={"job_id": job_ids(ravi, marker)[0]}).json()
        notes = {**ROUND, "notes": f"Notes {marker}"}
        assert ravi.post(f"/api/v1/applications/{app['id']}/rounds", json=notes).status_code == 201
        search = {"name": f"Search {marker}", "filters": {}}
        assert ravi.post("/api/v1/saved-searches", json=search).status_code == 201
        assert personal_cells(opened(ravi)).count(marker) >= 3
    with signed_in_client("meera@example.com") as meera:
        theirs = personal_cells(opened(meera))
    assert marker not in theirs


async def test_h7_workbook_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        response = client.get(WORKBOOK)
    assert response.status_code == 401


async def test_co_xls_01_a_long_job_description_is_cut_to_what_excel_holds(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot and Kafka. " * 2000)
    with signed_in_client("ravi@example.com") as client:
        java = job_ids(client, marker)[2]
        assert client.post("/api/v1/applications", json={"job_id": java}).status_code == 201
        book = opened(client)
    (row,) = [r for r in table(book, "Applications")[1:] if r[0] == f"Java Developer {marker}"]
    assert len(row[19]) <= 32_767  # Excel's limit for one cell
    assert row[19].startswith("Spring Boot and Kafka.")
    assert row[19].endswith("(cut: a cell holds 32,767 characters; the job page has it all)")


async def test_co_xls_01_the_resume_column_names_the_version_for_that_job(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, (ingest_pool, app_pool, queue_pool), client_name())
        document = await approved(client, (ingest_pool, app_pool, queue_pool), s)
        assert client.post("/api/v1/applications", json={"job_id": s.job_id}).status_code == 201
        title = client.get(f"/api/v1/jobs/{s.job_id}").json()["title"]
        day = listed(client)[document["id"]]["approved_at"][:10]
        book = opened(client)
    rows = [r for r in table(book, "Applications")[1:] if r[0] == title]
    assert [r[18] for r in rows] == [f"approved {day}"]


def test_co_xls_01_a_cut_cell_stays_in_excels_limit_after_the_formula_guard() -> None:
    # safe_cell puts a ' before = + - @, so a cut text starting with "- " must leave room for it;
    # one character over and Excel calls the whole file damaged.
    for text in ("- " + "a" * 40_000, "-" + "a" * (CELL_LIMIT - 1), "=" * CELL_LIMIT):
        shown = _cell(_whole_or_cut(text))
        assert isinstance(shown, str)
        assert len(shown) <= CELL_LIMIT, len(shown)

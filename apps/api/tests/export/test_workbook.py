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

from careeros_api.export.service import dashboard
from tests.applications.test_export import private_job
from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.interviews.test_rounds import ROUND
from tests.support.client import signed_in_client
from tests.support.jobs import seed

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

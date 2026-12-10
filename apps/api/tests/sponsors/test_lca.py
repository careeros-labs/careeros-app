"""H-1B filing history per employer from the US Department of Labor's public LCA disclosure files
(one file per quarter): only yearly counts per employer are kept, never the files' contact names
or emails. Made-up files, made-up companies."""

from datetime import date
from pathlib import Path
from typing import Any

import openpyxl
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.sponsors import read_years
from careeros_api.sponsors.lca import aggregate
from careeros_api.sponsors.load import load_file

pytestmark = pytest.mark.anyio

HEADER = [
    "CASE_NUMBER",
    "CASE_STATUS",
    "DECISION_DATE",
    "VISA_CLASS",
    "JOB_TITLE",
    "NEW_EMPLOYMENT",
    "EMPLOYER_NAME",
    "EMPLOYER_POC_EMAIL",
    "AGENT_ATTORNEY_LAST_NAME",
    "WORKSITE_STATE",
]
ROWS: list[list[Any]] = [
    [
        "I-1",
        "Certified",
        date(2025, 3, 2),
        "H-1B",
        "Data Engineer",
        1,
        "Zq Systems, Inc.",
        "lina@example.com",
        "Ravi",
        "TX",
    ],
    [
        "I-2",
        "Certified",
        date(2025, 9, 20),
        "H-1B",
        "data engineer ",
        2,
        "ZQ SYSTEMS INC",
        "lina@example.com",
        "Ravi",
        "TX",
    ],
    [
        "I-3",
        "Certified - Withdrawn",
        date(2025, 5, 1),
        "H-1B",
        "Java Developer",
        1,
        "Zq Systems, Inc.",
        "lina@example.com",
        "Ravi",
        "NJ",
    ],
    [
        "I-4",
        "Denied",
        date(2025, 6, 1),
        "H-1B",
        "Java Developer",
        0,
        "Zq Systems, Inc.",
        "lina@example.com",
        "Ravi",
        "NJ",
    ],
    [
        "I-5",
        "Withdrawn",
        date(2025, 7, 1),
        "H-1B",
        "QA Analyst",
        0,
        "Zq Systems, Inc.",
        "lina@example.com",
        "Ravi",
        "CA",
    ],
    # The real files end with many empty rows.
    [None] * len(HEADER),
    # Not H-1B: an E-3 filing is left out.
    [
        "I-6",
        "Certified",
        date(2025, 8, 1),
        "E-3 Australian",
        "Data Engineer",
        1,
        "Zq Systems, Inc.",
        "lina@example.com",
        "Ravi",
        "TX",
    ],
    [
        "I-7",
        "Certified",
        date(2025, 4, 4),
        "H-1B",
        "Nurse",
        1,
        "Meera Care LLC",
        "sam@example.com",
        "Arjun",
        "WA",
    ],
]


def lca_file(tmp_path: Path, rows: list[list[Any]] = ROWS, quarter: int = 4) -> Path:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(HEADER)
    for row in rows:
        sheet.append(row)
    path = tmp_path / f"LCA_Disclosure_Data_FY2025_Q{quarter}.xlsx"
    book.save(path)
    return path


def test_co_ing_07_counts_each_employers_h1b_filings_for_the_year(tmp_path: Path) -> None:
    years = {y["name_key"]: y for y in aggregate([lca_file(tmp_path)], 2025)}
    zq = years["zq systems"]
    assert zq["legal_name"] == "Zq Systems, Inc."  # the name filed most often
    assert (zq["filings"], zq["certified"], zq["certified_withdrawn"]) == (5, 2, 1)
    assert (zq["withdrawn"], zq["denied"], zq["new_employment"]) == (1, 1, 3)
    assert zq["top_titles"] == [["Data Engineer", 2], ["Java Developer", 2], ["QA Analyst", 1]]
    assert zq["states"] == [["NJ", 2], ["TX", 2], ["CA", 1]]
    assert zq["as_of"] == date(2025, 9, 20)
    assert years["meera care"]["filings"] == 1


def test_co_ing_07_a_case_in_two_quarter_files_counts_once_with_its_latest_decision(
    tmp_path: Path,
) -> None:
    q1 = lca_file(tmp_path, [ROWS[0], ROWS[-1]], quarter=1)
    later = [*ROWS[0][:1], "Certified - Withdrawn", date(2025, 6, 10), *ROWS[0][3:]]
    q3 = lca_file(tmp_path, [later], quarter=3)
    zq = {y["name_key"]: y for y in aggregate([q1, q3], 2025)}["zq systems"]
    assert (zq["filings"], zq["certified"], zq["certified_withdrawn"]) == (1, 0, 1)
    assert zq["source_file"] == (
        "LCA_Disclosure_Data_FY2025_Q1.xlsx, LCA_Disclosure_Data_FY2025_Q3.xlsx"
    )


def test_co_ing_07_no_contact_or_lawyer_data_is_kept(tmp_path: Path) -> None:
    kept = str(aggregate([lca_file(tmp_path)], 2025))
    for person in ("lina@example.com", "sam@example.com", "Ravi", "Arjun"):
        assert person not in kept


def test_co_ing_07_a_file_without_the_needed_columns_is_refused(tmp_path: Path) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["CASE_NUMBER", "SOMETHING_ELSE"])
    path = tmp_path / "wrong.xlsx"
    book.save(path)
    with pytest.raises(ValueError, match="EMPLOYER_NAME"):
        aggregate([path], 2025)


async def test_co_ing_07_loading_a_year_again_replaces_it_and_the_app_only_reads(
    tmp_path: Path, ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool
) -> None:
    first = await load_file(ingest_pool, [lca_file(tmp_path)], 2025)
    again = await load_file(ingest_pool, [lca_file(tmp_path, ROWS[:2])], 2025)
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        found = await read_years(conn, "zq systems")
    assert (first, again) == (2, 1)  # employers stored
    assert [(y["fiscal_year"], y["filings"], y["source_file"]) for y in found] == [
        (2025, 2, "LCA_Disclosure_Data_FY2025_Q4.xlsx")
    ]
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        loads = await (
            await conn.execute("SELECT source_file, as_of FROM lca_loads WHERE fiscal_year = 2025")
        ).fetchall()
    # One row per loaded year, replaced with the year: the job page reads years from here.
    assert loads == [("LCA_Disclosure_Data_FY2025_Q4.xlsx", date(2025, 9, 20))]
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute("DELETE FROM employer_lca_years")


def test_co_ing_07_a_file_from_another_fiscal_year_is_refused(tmp_path: Path) -> None:
    # FY2025 runs from 1 Oct 2024 to 30 Sep 2025; a May 2024 decision belongs to FY2024.
    early = [[*ROWS[0][:2], date(2024, 5, 1), *ROWS[0][3:]]]
    with pytest.raises(ValueError, match="FY2025"):
        aggregate([lca_file(tmp_path, early)], 2025)


def test_co_ing_07_the_same_employer_matches_across_spellings(tmp_path: Path) -> None:
    rows = [
        [f"S-{n}", "Certified", date(2025, 3, 2), "H-1B", "Analyst", 1, name, "", "", "TX"]
        for n, name in enumerate(
            ("The Zq Group, L.L.C.", "ZQ GROUP LLP", "Zq Group", "Zq Group, P.L.L.C.")
        )
    ]
    keys = {y["name_key"] for y in aggregate([lca_file(tmp_path, rows)], 2025)}
    assert keys == {"zq group"}


def test_co_ing_07_a_broken_number_cell_counts_as_zero(tmp_path: Path) -> None:
    broken = [[*ROWS[0][:5], "1e400", *ROWS[0][6:]]]
    zq = aggregate([lca_file(tmp_path, broken)], 2025)[0]
    assert (zq["filings"], zq["new_employment"]) == (1, 0)


async def test_co_ing_07_a_file_without_h1b_rows_never_wipes_a_year_by_accident(
    tmp_path: Path, ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool
) -> None:
    await load_file(ingest_pool, [lca_file(tmp_path)], 2025)
    e3_only = [[*ROWS[-1][:3], "E-3 Australian", *ROWS[-1][4:]]]
    with pytest.raises(ValueError, match="no H-1B"):
        await load_file(ingest_pool, [lca_file(tmp_path, e3_only)], 2025)
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        kept = await read_years(conn, "zq systems")
    assert [y["fiscal_year"] for y in kept] == [2025]  # the year is still there
    await load_file(ingest_pool, [lca_file(tmp_path, e3_only)], 2025, force_empty=True)
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        gone = await read_years(conn, "zq systems")
        loads = await (
            await conn.execute("SELECT count(*) FROM lca_loads WHERE fiscal_year = 2025")
        ).fetchone()
    assert (gone, loads) == ([], (0,))

"""The job page shows the employer's H-1B filing history: the last three fiscal years, with the
name as filed, the source and its date, and that a filing is not a promise. Made-up companies."""

from datetime import date

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.sponsors import _HISTORY
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def filed(admin_db: str, key: str, years: dict[int, int]) -> None:
    with psycopg.connect(admin_db) as conn:
        for year, filings in years.items():
            conn.execute(
                "INSERT INTO employer_lca_years (name_key, fiscal_year, legal_name, filings,"
                " certified, certified_withdrawn, withdrawn, denied, new_employment, top_titles,"
                " states, source_file, as_of) VALUES (%s, %s, %s, %s, %s, 0, 0, 0, %s,"
                " '[]', '[]', %s, %s)",
                (
                    key,
                    year,
                    "EXAMPLE HEALTH LLC",
                    filings,
                    max(0, filings - 2),
                    filings // 2,
                    f"LCA_Disclosure_Data_FY{year}_Q1.xlsx, LCA_Disclosure_Data_FY{year}_Q4.xlsx",
                    date(year, 9, 30),
                ),
            )
            conn.execute(
                "INSERT INTO lca_loads (fiscal_year, source_file, as_of) VALUES (%s, %s, %s)"
                " ON CONFLICT (fiscal_year) DO NOTHING",
                (
                    year,
                    f"LCA_Disclosure_Data_FY{year}_Q1.xlsx, LCA_Disclosure_Data_FY{year}_Q4.xlsx",
                    date(year, 9, 30),
                ),
            )


async def test_co_ing_07_job_detail_shows_three_years_of_filings_with_the_source(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    filed(admin_db, f"example health {marker}", {2022: 9, 2023: 10, 2024: 20, 2025: 42})
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        detail = client.get(f"/api/v1/jobs/{job['id']}").json()
    history = detail["sponsor_history"]
    assert history["legal_name"] == "EXAMPLE HEALTH LLC"
    assert [
        (y["fiscal_year"], y["filings"], y["certified"], y["new_positions"])
        for y in history["years"]
    ] == [
        (2025, 42, 40, 21),
        (2024, 20, 18, 10),
        (2023, 10, 8, 5),
    ]
    assert history["as_of"] == "2025-09-30"
    assert history["source"] == "US Department of Labor, LCA disclosure data"
    assert history["files"].startswith("LCA_Disclosure_Data_FY2025_Q1.xlsx")
    assert history["note"] == (
        "An LCA is a wage filing, not a promise to sponsor you. We matched the employer by name,"
        " and that match can be wrong."
    )
    assert "sponsor_history" not in job  # the job list stays light; only the job page has it


async def test_co_ing_07_no_filings_found_means_no_history(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        detail = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert detail["sponsor_history"] is None


async def test_co_ing_07_a_loaded_year_without_filings_shows_zero(
    ingest_pool: AsyncConnectionPool, world: World, admin_db: str
) -> None:
    marker = await seed(ingest_pool)
    # Other employers make 2024 and 2025 loaded years; this one filed only in 2023.
    filed(admin_db, f"zq other {marker}", {2024: 1, 2025: 1})
    filed(admin_db, f"example health {marker}", {2023: 7})
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        years = client.get(f"/api/v1/jobs/{job['id']}").json()["sponsor_history"]["years"]
    assert [(y["fiscal_year"], y["filings"]) for y in years] == [(2025, 0), (2024, 0), (2023, 7)]


async def test_co_ing_07_the_job_page_reads_counts_by_key_never_by_scan(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        # Price scans out, like the search guard: the plan must use the primary keys.
        await conn.execute("SET LOCAL enable_seqscan = off")
        await conn.execute("SET LOCAL enable_bitmapscan = off")
        plan = "\n".join(
            row[0]
            for row in await (
                await conn.execute(
                    "EXPLAIN " + _HISTORY.replace("%(years)s", "3").replace("%(key)s", "'zq'")
                )
            ).fetchall()
        )
    assert "employer_lca_years_pkey" in plan
    assert "Seq Scan on employer_lca_years" not in plan
    assert "employer_lca_years_year_idx" not in plan  # no walk over every loaded year's rows
    assert "lca_loads_pkey" in plan

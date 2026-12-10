"""H-1B filing history per employer from public Department of Labor LCA files. A filing is a wage
form, not a promise to sponsor anyone."""

from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row

# The book shows the last three fiscal years.
YEARS_SHOWN = 3
SOURCE = "US Department of Labor, LCA disclosure data"
NOTE = (
    "An LCA is a wage filing, not a promise to sponsor you. We matched the employer by name,"
    " and that match can be wrong."
)


async def read_years(conn: AsyncConnection, name_key: str) -> list[dict[str, Any]]:
    """The employer's newest fiscal years, newest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT fiscal_year, legal_name, filings, certified, new_employment, top_titles,"
            " states, source_file, as_of FROM employer_lca_years WHERE name_key = %s"
            " ORDER BY fiscal_year DESC LIMIT %s",
            (name_key, YEARS_SHOWN),
        )
        return await cur.fetchall()


async def history(conn: AsyncConnection, name_key: str) -> dict[str, Any] | None:
    """The job page's sponsor history for a normalised company name (jobs' norm_company); None
    when it has no H-1B filings in the loaded years, or no name."""
    years = await read_years(conn, name_key) if name_key else []
    if not years:
        return None
    newest = years[0]
    return {
        "legal_name": newest["legal_name"],
        "years": [
            {
                "fiscal_year": y["fiscal_year"],
                "filings": y["filings"],
                "certified": y["certified"],
                "new_hires": y["new_employment"],
            }
            for y in years
        ],
        "source": SOURCE,
        "files": newest["source_file"],
        "as_of": newest["as_of"],
        "note": NOTE,
    }


__all__ = ["YEARS_SHOWN", "history", "read_years"]

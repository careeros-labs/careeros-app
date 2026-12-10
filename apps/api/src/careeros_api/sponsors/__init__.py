"""H-1B filing history per employer from public Department of Labor LCA files. A filing is a wage
form, not a promise to sponsor anyone."""

from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from careeros_api.sponsors.lca import name_key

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


# The newest loaded fiscal years (lca_loads, a few rows), each with this employer's counts by
# primary key (0 when it filed none that year): no scan of the counts on a job page.
_HISTORY = """
SELECT y.fiscal_year, y.source_file, y.as_of, e.legal_name,
       coalesce(e.filings, 0) AS filings, coalesce(e.certified, 0) AS certified,
       coalesce(e.new_employment, 0) AS new_positions
FROM (SELECT fiscal_year, source_file, as_of FROM lca_loads
      ORDER BY fiscal_year DESC LIMIT %(years)s) y
LEFT JOIN employer_lca_years e ON e.name_key = %(key)s AND e.fiscal_year = y.fiscal_year
ORDER BY y.fiscal_year DESC
"""


async def history(conn: AsyncConnection, company: str | None) -> dict[str, Any] | None:
    """The job page's sponsor history: the newest loaded fiscal years for this company. None when
    it filed nothing in them, or has no name."""
    key = name_key(company)
    if not key:
        return None
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_HISTORY, {"years": YEARS_SHOWN, "key": key})
        rows = await cur.fetchall()
    names = [r["legal_name"] for r in rows if r["legal_name"]]
    if not names:
        return None
    return {
        "legal_name": names[0],
        "years": [
            {k: r[k] for k in ("fiscal_year", "filings", "certified", "new_positions")}
            for r in rows
        ],
        "source": SOURCE,
        "files": rows[0]["source_file"],
        "as_of": rows[0]["as_of"],
        "note": NOTE,
    }


__all__ = ["YEARS_SHOWN", "history", "read_years"]

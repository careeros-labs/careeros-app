"""H-1B filing history per employer from public Department of Labor LCA files. A filing is a wage
form, not a promise to sponsor anyone."""

from pathlib import Path
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.sponsors.lca import aggregate

# The book shows the last three fiscal years.
YEARS_SHOWN = 3

_INSERT = (
    "INSERT INTO employer_lca_years (name_key, fiscal_year, legal_name, filings, certified,"
    " certified_withdrawn, withdrawn, denied, new_employment, top_titles, states, source_file,"
    " as_of) VALUES (%(name_key)s, %(fiscal_year)s, %(legal_name)s, %(filings)s, %(certified)s,"
    " %(certified_withdrawn)s, %(withdrawn)s, %(denied)s, %(new_employment)s, %(top_titles)s,"
    " %(states)s, %(source_file)s, %(as_of)s)"
)


async def load_file(ingest_pool: AsyncConnectionPool, paths: list[Path], fiscal_year: int) -> int:
    """Replaces that fiscal year with the counts of its quarter files, in one transaction; the
    number of employers stored. The files are read before the transaction opens."""
    years = aggregate(paths, fiscal_year)
    rows = [y | {"top_titles": Jsonb(y["top_titles"]), "states": Jsonb(y["states"])} for y in years]
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        await conn.execute("DELETE FROM employer_lca_years WHERE fiscal_year = %s", (fiscal_year,))
        await conn.execute("DELETE FROM lca_loads WHERE fiscal_year = %s", (fiscal_year,))
        async with conn.cursor() as cur:
            await cur.executemany(_INSERT, rows)
        if years:
            await conn.execute(
                "INSERT INTO lca_loads (fiscal_year, source_file, as_of) VALUES (%s, %s, %s)",
                (fiscal_year, years[0]["source_file"], years[0]["as_of"]),
            )
    return len(rows)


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


__all__ = ["YEARS_SHOWN", "load_file", "read_years"]

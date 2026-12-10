"""Loads a fiscal year's LCA files into employer_lca_years (the worker_main load-lca command)."""

from pathlib import Path

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.sponsors.lca import aggregate

_INSERT = (
    "INSERT INTO employer_lca_years (name_key, fiscal_year, legal_name, filings, certified,"
    " certified_withdrawn, withdrawn, denied, new_employment, top_titles, states, source_file,"
    " as_of) VALUES (%(name_key)s, %(fiscal_year)s, %(legal_name)s, %(filings)s, %(certified)s,"
    " %(certified_withdrawn)s, %(withdrawn)s, %(denied)s, %(new_employment)s, %(top_titles)s,"
    " %(states)s, %(source_file)s, %(as_of)s)"
)


async def load_file(
    ingest_pool: AsyncConnectionPool, paths: list[Path], fiscal_year: int, force_empty: bool = False
) -> int:
    """Replaces that fiscal year with the counts of its quarter files, in one transaction; the
    number of employers stored. The files are read before the transaction opens. Files with no
    H-1B rows are refused, so a wrong file never wipes a year; force_empty clears it on purpose."""
    years = aggregate(paths, fiscal_year)
    if not years and not force_empty:
        raise ValueError(
            f"the files have no H-1B rows; FY{fiscal_year} is kept (use --force-empty to clear it)"
        )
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

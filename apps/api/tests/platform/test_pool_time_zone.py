import pytest
from psycopg_pool import AsyncConnectionPool

pytestmark = pytest.mark.anyio


async def test_every_app_connection_counts_days_in_utc(app_pool: AsyncConnectionPool) -> None:
    """The app's Python code counts days in UTC; current_date and timestamp text must agree,
    also on a Mac whose Postgres runs in local time."""
    async with app_pool.connection() as conn:
        cur = await conn.execute("SHOW TimeZone")
        assert await cur.fetchone() == ("UTC",)

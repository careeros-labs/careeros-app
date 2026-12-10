from psycopg_pool import AsyncConnectionPool


def make_pool(conninfo: str, *, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    """Returns a closed pool; the app opens it at startup.

    PgBouncer in transaction mode does not keep prepared statements, so they are off.
    TimeZone is UTC, like the app's Python code, so current_date and timestamp text agree with it
    on any server (a Mac's Postgres runs in local time; CI and the server in UTC).
    """
    return AsyncConnectionPool(
        conninfo,
        min_size=min_size,
        max_size=max_size,
        open=False,
        kwargs={"prepare_threshold": None, "options": "-c TimeZone=UTC"},
    )

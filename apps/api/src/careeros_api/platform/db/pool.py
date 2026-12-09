from psycopg_pool import AsyncConnectionPool


def make_pool(conninfo: str, *, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    """Returns a closed pool; the app opens it at startup.

    PgBouncer in transaction mode does not keep prepared statements, so they are off.
    """
    return AsyncConnectionPool(
        conninfo,
        min_size=min_size,
        max_size=max_size,
        open=False,
        kwargs={"prepare_threshold": None},
    )

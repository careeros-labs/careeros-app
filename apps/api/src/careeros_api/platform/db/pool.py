from psycopg_pool import AsyncConnectionPool


def make_pool(conninfo: str, *, max_size: int = 10) -> AsyncConnectionPool:
    """A closed pool; open it in the app lifespan.

    Prepared statements are off because PgBouncer may sit in front (Backend §2).
    """
    return AsyncConnectionPool(
        conninfo,
        min_size=1,
        max_size=max_size,
        open=False,
        kwargs={"prepare_threshold": None},
    )

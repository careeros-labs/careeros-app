import pytest
from psycopg_pool import AsyncConnectionPool


@pytest.fixture
def pools(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> tuple[AsyncConnectionPool, AsyncConnectionPool, AsyncConnectionPool]:
    return ingest_pool, app_pool, queue_pool

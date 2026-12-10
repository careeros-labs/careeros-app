from collections.abc import AsyncIterator

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import make_pool
from tests.conftest import as_role


@pytest.fixture
async def relay_pool(admin_db: str) -> AsyncIterator[AsyncConnectionPool]:
    pool = make_pool(as_role("careeros_relay"), max_size=1)
    await pool.open()
    yield pool
    await pool.close()

"""Migration 0194: an approved resume version can be marked sent, and a sent one never changes
again, in any column (sent_is_frozen). Run as the app role. The model is a fake."""

from uuid import UUID, uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.platform.db import scoped_tx
from careeros_api.tailor import repo
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import Pools, approved, client_name, job

pytestmark = pytest.mark.anyio

# Every column the app role may update on a document, each tried on a sent one.
CHANGES = (
    "UPDATE documents SET status = 'approved' WHERE id = %s",
    "UPDATE documents SET sent_to = 'Another Vendor' WHERE id = %s",
    "UPDATE documents SET sent_at = now() - interval '1 day' WHERE id = %s",
    "UPDATE documents SET version = version + 1 WHERE id = %s",
    "UPDATE documents SET approved_at = now() WHERE id = %s",
)


@pytest.fixture
def pools(
    ingest_pool: AsyncConnectionPool, app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool
) -> Pools:
    return ingest_pool, app_pool, queue_pool


async def test_0194_approved_becomes_sent_then_nothing_changes_it(
    pools: Pools, world: World
) -> None:
    with signed_in_client(f"frozen-{uuid7().hex[-8:]}@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        document = await approved(client, pools, s)
        me = client.get("/api/v1/me").json()
    workspace, user = UUID(me["workspace_id"]), UUID(me["id"])
    app_pool = pools[1]

    async with scoped_tx(app_pool, user_id=user, workspace_id=workspace) as conn:
        sent = await repo.mark_resume_sent(conn, workspace, user, UUID(s.job_id), None)
    assert sent == UUID(document["id"])

    read = "SELECT status, sent_to, sent_at, version, approved_at FROM documents WHERE id = %s"
    async with scoped_tx(app_pool, user_id=user, workspace_id=workspace) as conn:
        before = await (await conn.execute(read, (sent,))).fetchone()
    assert before is not None
    assert before[0] == "sent"
    assert before[2] is not None

    for change in CHANGES:
        async with scoped_tx(app_pool, user_id=user, workspace_id=workspace) as conn:
            cur = await conn.execute(change, (sent,))
            assert cur.rowcount == 0, change
    async with scoped_tx(app_pool, user_id=user, workspace_id=workspace) as conn:
        after = await (await conn.execute(read, (sent,))).fetchone()
    assert after == before

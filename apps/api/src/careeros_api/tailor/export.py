"""The person's tailoring runs and tailored documents for "Download everything", opened."""

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.tailor import repo, service


async def export_tailoring(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    # Row-level security keeps only this person's rows in both tables.
    tx = scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id)
    async with tx as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(repo._RUN + " ORDER BY created_at")
        runs = await cur.fetchall()
        await cur.execute("SELECT id FROM documents ORDER BY created_at")
        ids = [row["id"] for row in await cur.fetchall()]
    documents = [
        (await service.get_document(pool, kek, who, i)).model_dump(mode="json") for i in ids
    ]
    return {"runs": runs, "documents": documents}

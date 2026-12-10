"""The person's tailoring runs, tailored documents and pins for "Download everything", opened."""

from typing import Any

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.tailor import repo, service


async def export_tailoring(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        runs, ids = await repo.runs_and_document_ids_of(conn, who.user_id)
        pins = await repo.all_pins(conn)
    documents = [
        (await service.get_document(pool, kek, who, i)).model_dump(mode="json") for i in ids
    ]
    return {"runs": runs, "documents": documents, "pins": pins}

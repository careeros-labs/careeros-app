"""A job post the person copied from a Telegram or WhatsApp group becomes a private job, read by
the same rules as vendor mail (mailjobs.vendor_job): the same facts and warnings. Pure parsing:
no link is ever fetched, and the text is data, never instructions."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs import repo as jobs_repo
from careeros_api.mailjobs import Message
from careeros_api.mailjobs.vendor import vendor_job
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import AppError

PASTE_SOURCE = "paste"


class NoJobFoundError(AppError):
    status: ClassVar[int] = 422
    code: ClassVar[str] = "no_job_found"
    message: ClassVar[str] = (
        "No job could be read from that text. Paste the post with its role, and its rate, client"
        " or duration."
    )


async def paste(
    pool: AsyncConnectionPool, who: Principal, text: str, came_from: str
) -> tuple[UUID, bool, str]:
    """(job id, created, title). The same post pasted again gives the same job."""
    now = datetime.now(UTC)
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    found = vendor_job(Message(sender="", subject=first_line[:300], date=now, text=text))
    if found is None:
        raise NoJobFoundError
    facts = dict(found.facts)
    if found.company:
        facts["company_as_given"] = {
            "value": found.company,
            "quote": found.company,
            "source": "source_field",
            "confidence": 1.0,
        }
    raw: dict[str, Any] = {"kind": "pasted", "from": came_from}
    key = found.job.source_job_id
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # Takes a lock until the transaction ends, so two pastes at once make one job.
        earlier = await jobs_repo.captured_job(conn, who.workspace_id, key, PASTE_SOURCE)
        if earlier is not None:
            return earlier, False, found.job.title
        job_id = await jobs_repo.add_private_job(
            conn,
            who.workspace_id,
            who.user_id,
            replace(found.job, posted_at=now),
            facts,
            raw,
            source=PASTE_SOURCE,
        )
    return job_id, True, found.job.title

"""Non-solicit radar: a job that names the client of one of the person's own contracts whose
checklist marks "Non-solicit" as in the contract. A note only; the job is never blocked."""

from uuid import UUID

from psycopg import AsyncConnection

from careeros_api.jobs.requisitions import end_client, norm_company
from careeros_api.jobs.schemas import JobCard, NonSolicitNoteOut


def job_names(card: JobCard, text: str | None) -> list[str]:
    """The employer and any stated end client, as written on the job."""
    names = [
        card.company.name if card.company else None,
        card.company_as_given.value,
        card.end_client.value,
        end_client(text),
    ]
    return [n for n in names if isinstance(n, str) and n.strip()]


async def notes(
    conn: AsyncConnection, workspace_id: UUID, user_id: UUID, job_id: UUID, names: list[str]
) -> list[NonSolicitNoteOut]:
    by_key = {norm_company(n): n for n in reversed(names)}  # the first name written wins
    by_key.pop("", None)
    if not by_key:
        return []
    # A clause binds only once the work started (an undone accept deletes the row), and the job
    # the contract came from naming its own client is no news.
    cur = await conn.execute(
        "SELECT c.id, c.client, c.vendor_chain FROM contracts c"
        " LEFT JOIN applications a ON a.workspace_id = c.workspace_id AND a.id = c.application_id"
        " WHERE c.workspace_id = %s AND c.user_id = %s AND c.client IS NOT NULL"
        " AND c.terms->>'non_solicit' = 'in_contract'"
        " AND (c.start_date IS NULL OR c.start_date <= current_date)"
        " AND a.job_id IS DISTINCT FROM %s ORDER BY c.created_at DESC, c.id DESC",
        (workspace_id, user_id, job_id),
    )
    # A whole-name match only: "Example Bank" never matches "Example Bank Labs".
    return [
        NonSolicitNoteOut(
            contract_id=cid,
            contract_client=client,
            job_client=by_key[norm_company(client)],
            vendor=chain[0] if chain else None,
        )
        for cid, client, chain in await cur.fetchall()
        if norm_company(client) in by_key
    ]

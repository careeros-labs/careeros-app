"""CO-RTR-02: before a vendor reply draft is offered, the person sees the RTRs already given for
that job, or one that looks the same. A mail names a person, not always a vendor company, so the
draft lists them all and the person decides. Fictional data; nothing is stored or sent.
"""

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.mail.test_mail_sync import FakeGmail
from tests.mail.test_reply_drafts import VENDOR, connected, draft, gmail, one_mail
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
__all__ = ["connected", "gmail"]  # fixtures used by name


def mail_job(admin_db: str, mail_id: str) -> str:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT s.job_id FROM mail_job_sources s JOIN mail_messages m"
            " ON m.provider_id = s.provider_id AND m.workspace_id = s.workspace_id"
            " WHERE m.id = %s",
            (mail_id,),
        ).fetchone()
    assert row is not None
    return str(row[0])


async def test_co_rtr_02_a_vendor_draft_lists_the_rtr_already_given_for_the_job(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    mail_id = await one_mail(app_pool, gmail, connected, VENDOR)
    job_id = mail_job(admin_db, mail_id)
    with signed_in_client("ravi@example.com") as client:
        before = draft(client, mail_id)
        given = client.post(
            "/api/v1/rtr",
            json={"vendor": "Bright Path IT", "title": "Java Developer", "job_id": job_id},
            headers={"Idempotency-Key": "0193b0a0-0000-7000-8000-00000000d201"},
        )
        after = draft(client, mail_id)
    assert before.status_code == 200, before.text
    assert before.json()["rtr_holders"] == []
    assert given.status_code == 201, given.text
    [holder] = after.json()["rtr_holders"]
    assert holder["vendor"] == "Bright Path IT"
    assert holder["sure"] is True  # the same job, not a guess
    assert "Bright Path IT" not in after.json()["text"]  # a note next to the draft, never in it

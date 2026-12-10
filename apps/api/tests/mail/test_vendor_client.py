"""CO-RTR-03 on mail: a vendor requirement that names no end client says so. Fictional data."""

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.mail.test_mail_sync import FakeGmail, vendor_mail
from tests.mail.test_reply_drafts import VENDOR, connected, gmail, one_mail
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
__all__ = ["connected", "gmail"]  # fixtures used by name


async def test_co_rtr_03_a_vendor_mail_without_an_end_client_says_so(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    mail_id = await one_mail(app_pool, gmail, connected, VENDOR)
    with signed_in_client("ravi@example.com") as client:
        detail = client.get(f"/api/v1/mail/messages/{mail_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["end_client_unknown"] is True


async def test_co_rtr_03_a_vendor_mail_naming_its_client_does_not(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    named = vendor_mail("Lina Park <lina@northstar-it.example>", "Example Bank", "$58/hr C2C", 10)
    mail_id = await one_mail(app_pool, gmail, connected, named)
    with signed_in_client("ravi@example.com") as client:
        detail = client.get(f"/api/v1/mail/messages/{mail_id}")
    assert detail.json()["end_client_unknown"] is False

"""Each kept mail carries a verdict with its reasons (CO-TRUST-03, CO-MAIL-16); the person can
report a flagged mail as fine. Gmail is the fake from test_mail_sync; everyone is made up."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person, World
from tests.mail.test_mail_inbox import (
    connected,  # noqa: F401  (fixture)
    gmail,  # noqa: F401  (fixture)
    inbox,
    mail,
)
from tests.mail.test_mail_sync import FakeGmail, run_sync
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SCAM = mail(
    "Priya Shah <priya@quickhire.example>",
    "Data Engineer opportunity",
    "I came across your profile. Are you open to a Data Engineer role with our client?"
    " To start you must pay a one-time marketing package of $4,500 first.",
)


def url(mail_id: str) -> str:
    return f"/api/v1/mail/messages/{mail_id}/triage-override"


async def test_co_trust_03_a_kept_mail_has_a_verdict_with_quoted_reasons(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(SCAM)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
    triage = item["triage"]
    assert triage["verdict"] == "scam risk"
    assert triage["overridden"] is False
    [fee] = [r for r in triage["reasons"] if r["code"] == "pay_to_work"]
    assert "marketing package" in fee["quote"]
    assert fee["text"]


async def test_co_trust_03_reporting_it_as_fine_is_stored_and_shown(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(SCAM)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        done = client.put(url(item["id"]), json={"fine": True})
        [after] = inbox(client)
        undone = client.put(url(item["id"]), json={"fine": False})
    assert done.status_code == 200, done.text
    assert done.json()["triage"]["overridden"] is True
    assert after["triage"]["overridden"] is True
    # The reasons stay: the person only says they have read them.
    assert after["triage"]["reasons"] == item["triage"]["reasons"]
    assert undone.json()["triage"]["overridden"] is False


async def test_co_trust_03_another_persons_mail_is_404(
    app_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    gmail.add(SCAM)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
    with signed_in_client("meera@example.com") as meera:
        assert meera.put(url(item["id"]), json={"fine": True}).status_code == 404
    with signed_in_client("ravi@example.com") as client:
        assert inbox(client)[0]["triage"]["overridden"] is False


async def test_co_trust_03_the_override_needs_sign_in_and_csrf(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        no_csrf = client.put(url(str(uuid7())), json={"fine": True}, headers={"X-CSRF-Token": ""})
        client.cookies.clear()
        anonymous = client.put(url(str(uuid7())), json={"fine": True})
    assert (no_csrf.status_code, anonymous.status_code) == (403, 401)

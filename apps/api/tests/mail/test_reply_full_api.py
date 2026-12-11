"""The full reply through the endpoint. Fictional data; nothing is stored or sent."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person, World
from tests.mail.test_mail_inbox import fake_google
from tests.mail.test_mail_sync import FakeGmail
from tests.mail.test_reply_drafts import (
    C2C as C2C_JSON,
)
from tests.mail.test_reply_drafts import (
    VENDOR,
    connected,
    draft,
    gmail,
    one_mail,
    save_preferences,
)
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio
__all__ = ["connected", "gmail"]  # fixtures used by name


async def test_the_endpoint_gives_the_full_reply_from_what_the_person_confirmed(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    mail_id = await one_mail(app_pool, gmail, connected, VENDOR)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        save_preferences(
            client, rate_floors=[C2C_JSON], work_status="green_card", work_status_consent=True
        )
        full = draft(client, mail_id).json()["full"]
        none = draft(client, mail_id, interested=False).json()["full"]
    assert full["subject"] == "Re: Java Developer - Remote"
    assert "Rate: $65/hr on C2C." in full["text"]
    assert "Work status: Green card holder (US permanent resident)." in full["text"]
    assert "{date}" in full["text"]  # no start date saved: a placeholder, never a guess
    assert "date" in full["placeholders"]
    assert any("rate floor" in s["source"] for s in full["sources"])
    assert none is None  # a polite no has no full reply


async def test_the_endpoint_never_claims_a_skill_without_a_confirmed_story(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    mail_id = await one_mail(app_pool, gmail, connected, VENDOR)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        save_preferences(client, skills=["Java"])  # only listed, not confirmed
        before = draft(client, mail_id).json()["full"]
        client.post("/api/v1/evidence", json={"action": "Wrote Java services.", "skills": ["Java"]})
        after = draft(client, mail_id).json()["full"]
    assert "Java (" not in before["text"]
    assert "Java (Wrote Java services)" in after["text"]


async def test_the_full_reply_is_not_for_another_person_and_needs_csrf(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, world: World
) -> None:
    mail_id = await one_mail(app_pool, gmail, connected, VENDOR)
    with signed_in_client("meera@example.com") as meera:
        assert draft(meera, mail_id).status_code == 404
        assert draft(meera, str(uuid7())).status_code == 404
    with signed_in_client("ravi@example.com") as ravi:
        url = f"/api/v1/mail/messages/{mail_id}/draft"
        assert ravi.post(url, json={}, headers={"X-CSRF-Token": ""}).status_code == 403

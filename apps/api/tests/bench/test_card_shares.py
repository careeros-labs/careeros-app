"""CO-PROF-09 with CO-FND-04: each time the person copies, prints or saves their submit card for a
named vendor, a consent row says who, when and which fields; they can withdraw it. After 14 days
with no share and no check-in, sharing waits for a "still looking?" answer. Fictional people."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/me/bench-card/shares"
SHARE = {"grantee": "Apex Staffing", "how": "copy", "fields": ["name", "title", "rate"]}


def test_co_prof_09_a_share_is_a_consent_row_the_person_can_withdraw(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=SHARE)
        bad = client.post(URL, json={**SHARE, "fields": ["ssn"]})
        listed = client.get(URL).json()
        with signed_in_client(fresh_email()) as other:
            theirs = other.post(f"{URL}/{made.json()['id']}/withdraw")
            seen_by_other = other.get(URL).json()["items"]
        withdrawn = client.post(f"{URL}/{made.json()['id']}/withdraw")
        again = client.post(f"{URL}/{made.json()['id']}/withdraw")
        after = client.get(URL).json()["items"]
        account = client.get("/api/v1/me").json()
    assert made.status_code == 201, made.text
    assert bad.status_code == 422
    [item] = listed["items"]
    assert (item["grantee"], item["how"], item["fields"]) == (
        "Apex Staffing",
        "copy",
        ["name", "title", "rate"],
    )
    assert item["withdrawn_at"] is None
    assert listed["still_looking_needed"] is False
    assert (theirs.status_code, seen_by_other) == (404, [])
    assert withdrawn.status_code == 200
    assert withdrawn.json()["withdrawn_at"] is not None
    assert again.status_code == 404  # already withdrawn
    assert after[0]["withdrawn_at"] is not None  # kept in the log, marked withdrawn
    assert account["id"]  # sign-in consents are untouched by withdrawing a share


def test_co_prof_09_after_14_quiet_days_sharing_waits_for_a_check_in(
    admin_db: str, world: World
) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=SHARE).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE consents SET granted_at = %s WHERE id = %s",
                (datetime.now(UTC) - timedelta(days=15), made["id"]),
            )
        quiet = client.get(URL).json()
        refused = client.post(URL, json=SHARE)
        checked = client.post(f"{URL}/still-looking")
        after = client.get(URL).json()
        shared = client.post(URL, json=SHARE)
    assert quiet["still_looking_needed"] is True
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "still_looking"
    assert checked.status_code == 201
    assert after["still_looking_needed"] is False
    assert shared.status_code == 201
    assert [i["grantee"] for i in after["items"]] == ["Apex Staffing"]  # the check-in is no share


def _away(admin_db: str, email: str, days: float) -> None:
    """Every session and card record of this person happened `days` ago (sessions last 14 idle
    days, so coming back after that is a new sign-in, as here)."""
    ago = datetime.now(UTC) - timedelta(days=days)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE sessions SET created_at = %s, last_seen_at = %s"
            " WHERE user_id = (SELECT id FROM users WHERE email = %s)",
            (ago, ago, email),
        )
        conn.execute(
            "UPDATE consents SET granted_at = %s"
            " WHERE user_id = (SELECT id FROM users WHERE email = %s)"
            " AND data_kind IN ('submit_card', 'job_search')",
            (ago, email),
        )


def test_co_prof_09_someone_back_after_15_days_is_asked_even_without_shares(
    admin_db: str, world: World
) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        assert client.get(URL).json()["still_looking_needed"] is False
    _away(admin_db, email, 15)
    with signed_in_client(email) as back:
        due = back.get(URL).json()
        refused = back.post(URL, json=SHARE)
        back.post(f"{URL}/still-looking")
        after = back.get(URL).json()
    assert due["still_looking_needed"] is True
    assert refused.status_code == 409
    assert after["still_looking_needed"] is False


def test_co_prof_09_someone_active_yesterday_is_not_asked(admin_db: str, world: World) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        client.post(URL, json=SHARE)
    _away(admin_db, email, 15)  # the share is 15 days old ...
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(  # ... but the app was used yesterday
            "UPDATE sessions SET last_seen_at = now() - interval '1 day'"
            " WHERE user_id = (SELECT id FROM users WHERE email = %s)",
            (email,),
        )
    with signed_in_client(email) as back:
        assert back.get(URL).json()["still_looking_needed"] is False


def test_co_prof_09_a_new_person_shares_without_a_check_in(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.get(URL).json()
    assert first == {"items": [], "still_looking_needed": False}


@pytest.mark.anyio
async def test_co_prof_09_the_export_pairs_a_withdrawal_with_its_share(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    grantee = f"Vendor {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        made = client.post(URL, json={**SHARE, "grantee": grantee}).json()
        client.post(f"{URL}/{made['id']}/withdraw")
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    rows = [c for c in data["consents"] if c["grantee"] == grantee]
    share = next(c for c in rows if c["purpose"] == "vendor_submission")
    withdrawal = next(c for c in rows if c["purpose"] == "vendor_submission_withdrawn")
    assert share["id"] == made["id"]
    assert withdrawal["scope"] == share["id"]


def test_co_parse_02_showing_the_current_job_is_its_own_choice_on_the_record(world: World) -> None:
    """Many consultants must not name their client: off unless the person ticks it."""
    with signed_in_client(fresh_email()) as client:
        plain = client.post(URL, json=SHARE).json()
        named = client.post(URL, json={**SHARE, "shows_current_job": True}).json()
        listed = client.get(URL).json()["items"]
    assert (plain["shows_current_job"], named["shows_current_job"]) == (False, True)
    assert [i["shows_current_job"] for i in listed] == [True, False]  # newest first
    assert named["fields"] == plain["fields"] == SHARE["fields"]

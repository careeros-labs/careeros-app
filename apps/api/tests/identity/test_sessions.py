"""Signed-in devices: see them, end one, or sign out everywhere (extension sign-ins too).

Each test signs in its own made-up person, so ending "every" session never touches another test.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid7

import httpx2 as httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity.service import device_label
from careeros_api.platform.db import scoped_tx
from tests.conftest import World, as_role
from tests.identity.test_extension_sign_in import (
    REDIRECT,
    answer,
    consent,
    exchange,
    sha,
    token,
)
from tests.support.client import signed_in_client

SESSIONS = "/auth/sessions"
SNAPSHOT = "/api/v1/profiles/default/fill-snapshot"


@contextmanager
def person(email: str) -> Iterator[TestClient]:
    with signed_in_client(email, extension_redirects=REDIRECT) as client:
        yield client


def new_email(name: str) -> str:
    return f"{name}-{uuid7().hex[-10:]}@example.com"


def connect_extension(client: TestClient) -> dict[str, str]:
    """Signs the extension in for this person; returns its tokens. The cookie stays as it was."""
    code = answer(consent(client))["code"]
    cookies, csrf = dict(client.cookies), client.headers.pop("X-CSRF-Token")
    client.cookies.clear()
    tokens: dict[str, str] = exchange(client, code).json()
    client.cookies.update(cookies)
    client.headers["X-CSRF-Token"] = csrf
    return tokens


def by_token(client: TestClient, access: str) -> httpx.Response:
    cookies = dict(client.cookies)
    client.cookies.clear()
    try:
        return client.get(SNAPSHOT, headers={"Authorization": f"Bearer {access}"})
    finally:
        client.cookies.update(cookies)


def refreshed(client: TestClient, refresh_token: str) -> httpx.Response:
    cookies = dict(client.cookies)
    client.cookies.clear()
    try:
        return token(client, grant_type="refresh_token", refresh_token=refresh_token)
    finally:
        client.cookies.update(cookies)


def test_co_adm_01_lists_own_sessions_and_extension_grants(world: World) -> None:
    email = new_email("sam")
    with person(email) as laptop, person(email) as phone:
        connect_extension(laptop)
        listed = laptop.get(SESSIONS)
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert len(body["sessions"]) == 2
        assert [s["current"] for s in body["sessions"]].count(True) == 1
        assert {s["device"] for s in body["sessions"]} == {"Unknown device"}
        assert set(body["sessions"][0]) == {"id", "device", "created_at", "last_seen_at", "current"}
        # The phone sees the same two sessions; its own is the current one.
        from_phone = phone.get(SESSIONS).json()["sessions"]
        assert {s["id"] for s in from_phone} == {s["id"] for s in body["sessions"]}
        mine = [s["id"] for s in body["sessions"] if s["current"]]
        assert [s["id"] for s in from_phone if s["current"]] != mine
        [grant] = body["extensions"]
        assert grant["client_id"] == "careeros-extension"
        assert set(grant["scopes"]) == {"jobs:save", "fill:read"}
        assert set(grant) == {"id", "client_id", "scopes", "created_at", "last_used_at"}
    # Never the raw user agent.
    assert "testclient" not in listed.text


def test_co_adm_01_another_person_sees_none_and_gets_404(world: World) -> None:
    with person(new_email("lina")) as lina, person(new_email("arjun")) as arjun:
        connect_extension(lina)
        hers = lina.get(SESSIONS).json()
        his = arjun.get(SESSIONS).json()
        assert his["extensions"] == []
        assert {s["id"] for s in his["sessions"]}.isdisjoint({s["id"] for s in hers["sessions"]})
        for item in [*hers["sessions"], *hers["extensions"]]:
            response = arjun.delete(f"{SESSIONS}/{item['id']}")
            assert response.status_code == 404, response.text
            assert response.json()["error"]["code"] == "not_found"
        after = lina.get(SESSIONS).json()
        assert [s["id"] for s in after["sessions"]] == [s["id"] for s in hers["sessions"]]
        assert after["extensions"] == hers["extensions"]
        assert arjun.delete(f"{SESSIONS}/not-an-id").status_code == 404


def test_co_adm_01_end_one_session_or_one_extension_sign_in(world: World) -> None:
    email = new_email("priya")
    with person(email) as laptop, person(email) as phone:
        tokens = connect_extension(laptop)
        listed = laptop.get(SESSIONS).json()
        other = next(s["id"] for s in listed["sessions"] if not s["current"])
        assert laptop.delete(f"{SESSIONS}/{other}").status_code == 204
        assert phone.get(SESSIONS).status_code == 401
        assert laptop.get(SESSIONS).status_code == 200

        assert by_token(laptop, tokens["access_token"]).status_code == 200
        ended = laptop.delete(f"{SESSIONS}/{listed['extensions'][0]['id']}")
        assert ended.status_code == 204
        assert by_token(laptop, tokens["access_token"]).status_code == 401
        assert refreshed(laptop, tokens["refresh_token"]).json()["error"] == "invalid_grant"
        assert laptop.get(SESSIONS).json()["extensions"] == []
        # Ending it again: it is gone.
        assert laptop.delete(f"{SESSIONS}/{listed['extensions'][0]['id']}").status_code == 404


def test_co_adm_01_ending_the_current_session_clears_the_cookies(world: World) -> None:
    with person(new_email("ravi")) as client:
        current = next(s["id"] for s in client.get(SESSIONS).json()["sessions"] if s["current"])
        response = client.delete(f"{SESSIONS}/{current}")
        assert response.status_code == 204
        assert response.headers.get_list("set-cookie")
        assert client.get("/api/v1/me").status_code == 401


def test_co_adm_01_sign_out_everywhere_ends_sessions_and_extension_tokens(world: World) -> None:
    email = new_email("meera")
    with person(email) as laptop, person(email) as phone, person(new_email("sam")) as other:
        tokens = connect_extension(laptop)
        out = laptop.post(f"{SESSIONS}/revoke-all")
        assert out.status_code == 204, out.text
        cleared = " ".join(out.headers.get_list("set-cookie"))
        assert "__Host-session=" in cleared
        assert "__Host-csrf=" in cleared
        assert phone.get("/api/v1/me").status_code == 401
        laptop.cookies.clear()
        assert by_token(laptop, tokens["access_token"]).status_code == 401
        assert refreshed(laptop, tokens["refresh_token"]).json()["error"] == "invalid_grant"
        # Someone else stays signed in.
        assert other.get(SESSIONS).status_code == 200


def test_co_adm_01_sign_out_everywhere_needs_a_recent_sign_in(world: World, admin_db: str) -> None:
    email = new_email("arjun")
    with person(email) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE sessions s SET reauth_at = now() - interval '11 minutes' FROM users u"
                " WHERE u.id = s.user_id AND u.email = %s",
                (email,),
            )
        response = client.post(f"{SESSIONS}/revoke-all")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "reauth_required"
        assert client.get(SESSIONS).status_code == 200


def test_co_adm_01_expired_sessions_are_not_listed_and_cannot_be_ended(
    world: World, admin_db: str
) -> None:
    """Idle too long or past the absolute end: not listed, and ending one answers 404."""
    email = new_email("meera")
    with person(email) as laptop, person(email) as idle, person(email) as old:
        listed = laptop.get(SESSIONS).json()["sessions"]
        idle_id = next(s["id"] for s in idle.get(SESSIONS).json()["sessions"] if s["current"])
        old_id = next(s["id"] for s in old.get(SESSIONS).json()["sessions"] if s["current"])
        assert len(listed) == 3
        with psycopg.connect(admin_db, autocommit=True) as conn:
            for column, public_id in (
                ("idle_expires_at", idle_id),
                ("absolute_expires_at", old_id),
            ):
                conn.execute(
                    sql.SQL(
                        "UPDATE sessions SET {} = now() - interval '1 second'"
                        " WHERE encode(sha256(id), 'hex') = %s"
                    ).format(sql.Identifier(column)),
                    (public_id,),
                )
        left = [s["id"] for s in laptop.get(SESSIONS).json()["sessions"]]
        assert idle_id not in left
        assert old_id not in left
        assert len(left) == 1
        for public_id in (idle_id, old_id):
            assert laptop.delete(f"{SESSIONS}/{public_id}").status_code == 404


def test_co_adm_01_writes_need_the_csrf_token(world: World) -> None:
    with person(new_email("lina")) as client:
        client.headers.pop("X-CSRF-Token")
        assert client.post(f"{SESSIONS}/revoke-all").json()["error"]["code"] == "csrf_failed"
        assert client.delete(f"{SESSIONS}/x").json()["error"]["code"] == "csrf_failed"
        assert client.get(SESSIONS).status_code == 200


def test_co_adm_01_extension_token_cannot_use_these_routes(world: World) -> None:
    with person(new_email("priya")) as client:
        access = connect_extension(client)["access_token"]
        client.cookies.clear()
        bearer = {"Authorization": f"Bearer {access}"}
        assert client.get(SESSIONS, headers=bearer).status_code == 401
        assert client.post(f"{SESSIONS}/revoke-all", headers=bearer).status_code == 401


def test_co_adm_01_extension_sign_in_ends_after_its_lifetime(world: World, admin_db: str) -> None:
    with person(new_email("sam")) as client:
        young, old = connect_extension(client), connect_extension(client)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            for tokens, age in ((young, "29 days"), (old, "30 days 1 second")):
                conn.execute(
                    "UPDATE oauth_grants g SET created_at = now() - %s::interval"
                    " FROM oauth_tokens t WHERE t.grant_id = g.id AND t.token_hash = %s",
                    (age, sha(tokens["refresh_token"])),
                )
        assert refreshed(client, young["refresh_token"]).status_code == 200
        late = refreshed(client, old["refresh_token"])
        assert late.status_code == 400
        assert late.json()["error"] == "invalid_grant"
        with psycopg.connect(admin_db) as conn:
            row = conn.execute(
                "SELECT g.revoked_at IS NOT NULL FROM oauth_grants g JOIN oauth_tokens t"
                " ON t.grant_id = g.id WHERE t.token_hash = %s",
                (sha(old["refresh_token"]),),
            ).fetchone()
        assert row == (True,)
        assert len(client.get(SESSIONS).json()["extensions"]) == 1


def test_co_adm_01_lifetime_is_a_setting(world: World, admin_db: str) -> None:
    with signed_in_client(
        new_email("ravi"), extension_redirects=REDIRECT, oauth_grant_max_age_days=1
    ) as client:
        tokens = connect_extension(client)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE oauth_grants g SET created_at = now() - interval '25 hours'"
                " FROM oauth_tokens t WHERE t.grant_id = g.id AND t.token_hash = %s",
                (sha(tokens["refresh_token"]),),
            )
        assert refreshed(client, tokens["refresh_token"]).json()["error"] == "invalid_grant"


@pytest.mark.anyio
async def test_co_adm_01_app_cannot_read_or_end_grants_directly(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    for statement in (
        "SELECT * FROM oauth_grants",
        "UPDATE oauth_grants SET revoked_at = now()",
        "SELECT * FROM oauth_tokens",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            async with scoped_tx(
                app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id
            ) as c:
                await c.execute(statement)


def test_co_adm_01_app_cannot_call_the_refresh_without_a_lifetime(world: World) -> None:
    """The older oauth_refresh versions do not check the lifetime, so the app may not run them."""
    old_versions = (
        "SELECT oauth_refresh(%s, 'careeros-extension', %s, %s, interval '15 minutes',"
        " interval '7 days')",
        "SELECT oauth_refresh(%s, 'careeros-extension', %s, %s, interval '15 minutes',"
        " interval '7 days', NULL)",
    )
    with psycopg.connect(as_role("careeros_app")) as conn:
        for statement in old_versions:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement, (sha("old"), sha("new-a"), sha("new-r")))
            conn.rollback()


@pytest.mark.anyio
async def test_co_adm_01_grant_functions_without_a_person_do_nothing(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    async with scoped_tx(app_pool, user_id=None, workspace_id=None) as conn:
        listed = await (await conn.execute("SELECT * FROM oauth_grants_list('30 days')")).fetchall()
        ended = await (await conn.execute("SELECT oauth_grants_revoke(NULL)")).fetchone()
    assert listed == []
    assert ended == (0,)


@pytest.mark.parametrize(
    ("user_agent", "label"),
    [
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko)"
            " Chrome/131.0.0.0 Safari/537.36",
            "Chrome on Mac",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
            "Firefox on Windows",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)"
            " Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
            "Edge on Windows",
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15"
            " (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
            "Safari on iPhone",
        ),
        (
            "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko)"
            " Chrome/131.0.0.0 Mobile Safari/537.36",
            "Chrome on Android",
        ),
        ("testclient", "Unknown device"),
        ("", "Unknown device"),
        (None, "Unknown device"),
    ],
)
def test_co_adm_01_device_label_is_short(user_agent: str | None, label: str) -> None:
    assert device_label(user_agent) == label

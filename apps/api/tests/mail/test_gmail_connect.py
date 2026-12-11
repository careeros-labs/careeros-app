"""Connect Gmail, read-only: the redirect pair, the sealed refresh token, status and disconnect.

Google is faked: an injected HTTP client answers the token, key and revoke requests, and ID tokens
are signed with an RSA key made in the sign-in tests. Nothing goes over the network.
"""

import hashlib
import logging
import secrets
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from careeros_api.mail import service
from tests.conftest import World
from tests.identity.test_google_sign_in import (
    CERTS_URL,
    CLIENT_ID,
    CLIENT_SECRET,
    KEY,
    KID,
    TOKEN_URL,
    b64,
    jwt,
    public_jwk,
)
from tests.support.client import signed_in_client

REVOKE_URL = "https://oauth2.googleapis.com/revoke"
READONLY = "https://www.googleapis.com/auth/gmail.readonly"
CALLBACK = "/api/v1/mail/callback/google"


class FakeGoogle:
    def __init__(self) -> None:
        self.refresh_token = f"1//fake-refresh-{secrets.token_hex(8)}"
        self.scope = f"openid https://www.googleapis.com/auth/userinfo.email {READONLY}"
        self.email = "ravi@example.com"
        self.nonce = ""
        self.forms: list[dict[str, str]] = []
        self.revoked: list[str] = []
        self.revoke_status = 200
        self.revoke_down = False

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "GET" and url == CERTS_URL:
            return httpx2.Response(200, json={"keys": [public_jwk(KEY, KID)]})
        if request.method == "POST" and url == TOKEN_URL:
            self.forms.append(dict(parse_qsl(request.content.decode())))
            return httpx2.Response(200, json=self.token_answer())
        if request.method == "POST" and url == REVOKE_URL:
            if self.revoke_down:
                raise httpx2.ConnectError("Google is down", request=request)
            self.revoked.append(dict(parse_qsl(request.content.decode()))["token"])
            return httpx2.Response(self.revoke_status)
        return httpx2.Response(404)

    def token_answer(self) -> dict[str, Any]:
        now = int(time.time())
        claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "g-ravi-mailbox",
            "email": self.email,
            "email_verified": True,
            "iat": now,
            "exp": now + 300,
            "nonce": self.nonce,
        }
        return {
            "access_token": "fake-access-token",
            "expires_in": 3599,
            "refresh_token": self.refresh_token,
            "scope": self.scope,
            "token_type": "Bearer",
            "id_token": jwt({"alg": "RS256", "kid": KID}, claims, KEY),
        }


@pytest.fixture
def google(admin_db: str) -> FakeGoogle:
    # The database lives for the whole run; each test starts with no mailbox connected.
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM mail_accounts")
    return FakeGoogle()


def mail_client(
    email: str, google: FakeGoogle, **changes: Any
) -> AbstractContextManager[TestClient]:
    values: dict[str, Any] = {
        "public_url": "https://careeros.example",
        "google_client_id": CLIENT_ID,
        "google_client_secret": SecretStr(CLIENT_SECRET),
        "gmail_allowed_emails": "ravi@example.com, priya@example.com",
    }
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(google.handle))
    return signed_in_client(email, google_http=http, **(values | changes))


@pytest.fixture
def ravi(world: World, google: FakeGoogle) -> Iterator[TestClient]:
    with mail_client("ravi@example.com", google) as client:
        yield client


def start(client: TestClient, google: FakeGoogle) -> dict[str, str]:
    response = client.post("/api/v1/mail/connect/google")
    assert response.status_code == 200, response.text
    query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
    started = {name: values[0] for name, values in query.items()}
    google.nonce = started["nonce"]
    return started


def finish(client: TestClient, started: dict[str, str], **params: str) -> str:
    query = {"code": "fake-code", "state": started["state"]} | params
    response = client.get(CALLBACK, params=query, follow_redirects=False)
    assert response.status_code == 302, response.text
    assert "__Host-gmail" not in client.cookies
    return response.headers["location"]


def stored(admin_db: str, world: World) -> list[tuple[Any, ...]]:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT workspace_id, user_id, provider, address, scopes, token_enc, connected_at"
            " FROM mail_accounts"
        ).fetchall()


def test_co_mail_01_connect_url_asks_only_gmail_readonly_offline_with_pkce(
    ravi: TestClient, google: FakeGoogle
) -> None:
    response = ravi.post("/api/v1/mail/connect/google")
    assert response.status_code == 200
    url = urlsplit(response.json()["authorization_url"])
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "accounts.google.com",
        "/o/oauth2/v2/auth",
    )
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query["scope"].split() == ["openid", "email", READONLY]
    assert query["access_type"] == "offline"
    assert query["prompt"] == "consent"
    assert query["include_granted_scopes"] == "true"
    assert query["response_type"] == "code"
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == "https://careeros.example/api/v1/mail/callback/google"
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 32
    assert len(query["nonce"]) >= 32
    assert CLIENT_SECRET not in response.text
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-gmail=")
    for part in ("HttpOnly", "Secure", "Path=/", "SameSite=lax", "Max-Age=600"):
        assert part in cookie


def test_co_mail_01_connect_needs_the_csrf_token(ravi: TestClient) -> None:
    del ravi.headers["X-CSRF-Token"]
    response = ravi.post("/api/v1/mail/connect/google")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_co_mail_01_callback_stores_the_refresh_token_sealed_and_status_shows_it(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World, caplog: Any
) -> None:
    caplog.set_level(logging.DEBUG)
    started = start(ravi, google)
    assert finish(ravi, started) == "/settings?mail=connected"

    form = google.forms[-1]
    assert form["grant_type"] == "authorization_code"
    assert form["code"] == "fake-code"
    assert form["redirect_uri"] == "https://careeros.example/api/v1/mail/callback/google"
    assert b64(hashlib.sha256(form["code_verifier"].encode()).digest()) == started["code_challenge"]

    [row] = stored(admin_db, world)
    workspace_id, user_id, provider, address, scopes, token_enc, _ = row
    assert (workspace_id, user_id) == (world.ravi.workspace_id, world.ravi.user_id)
    assert (provider, address) == ("google", "ravi@example.com")
    assert READONLY in scopes
    plain = google.refresh_token.encode()
    assert plain not in bytes(token_enc)
    assert len(token_enc) == 12 + len(plain) + 16  # nonce + sealed text + GCM tag
    assert google.refresh_token not in caplog.text

    status = ravi.get("/api/v1/mail/status").json()
    assert status["connected"] is True
    assert status["can_connect"] is True
    assert status["address"] == "ravi@example.com"
    assert status["provider"] == "google"
    assert READONLY in status["scopes"]
    assert status["connected_at"] is not None
    assert status["last_sync_at"] is None
    assert google.refresh_token not in str(status)


def test_co_mail_01_connecting_again_replaces_the_old_connection(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    finish(ravi, start(ravi, google))
    first = stored(admin_db, world)[0][5]
    google.refresh_token = "1//fake-refresh-second"  # noqa: S105 (fake, tests only)
    assert finish(ravi, start(ravi, google)) == "/settings?mail=connected"
    [row] = stored(admin_db, world)
    assert bytes(row[5]) != bytes(first)


def test_co_mail_01_wrong_or_missing_state_is_refused(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    started = start(ravi, google)
    assert finish(ravi, started, state="not-the-state") == "/settings?mail_error=bad_state"
    assert finish(ravi, started) == "/settings?mail_error=bad_state"  # the cookie is gone now
    assert stored(admin_db, world) == []
    assert google.forms == []


def test_co_mail_01_denied_consent_stores_nothing(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    started = start(ravi, google)
    response = ravi.get(
        CALLBACK,
        params={"error": "access_denied", "state": started["state"]},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/settings?mail_error=denied"
    assert stored(admin_db, world) == []


def test_co_mail_01_another_signed_in_person_cannot_finish_the_connect(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    started = start(ravi, google)
    flow_cookie = ravi.cookies["__Host-gmail"]
    with mail_client("meera@example.com", google) as meera:
        meera.cookies.set("__Host-gmail", flow_cookie, domain="testserver.local", path="/")
        assert finish(meera, started) == "/settings?mail_error=wrong_person"
    assert stored(admin_db, world) == []
    assert google.forms == []


def test_co_mail_01_callback_without_a_session_goes_back_to_settings(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    started = start(ravi, google)
    del ravi.cookies["__Host-session"]
    assert finish(ravi, started) == "/settings?mail_error=unauthenticated"
    assert stored(admin_db, world) == []


def test_co_mail_01_grant_without_gmail_readonly_is_refused(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    google.scope = "openid https://www.googleapis.com/auth/userinfo.email"
    assert finish(ravi, start(ravi, google)) == "/settings?mail_error=scope_missing"
    assert stored(admin_db, world) == []


def test_co_mail_01_answer_without_a_refresh_token_is_refused(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    google.refresh_token = ""
    assert finish(ravi, start(ravi, google)) == "/settings?mail_error=bad_token"
    assert stored(admin_db, world) == []


def test_co_mail_01_mailbox_not_on_the_founders_list_is_refused(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    google.email = "ravi.other@example.com"
    assert finish(ravi, start(ravi, google)) == "/settings?mail_error=not_allowed"
    assert stored(admin_db, world) == []


def test_co_mail_01_person_not_on_the_founders_list_gets_403(
    world: World, google: FakeGoogle
) -> None:
    with mail_client("meera@example.com", google) as meera:
        response = meera.post("/api/v1/mail/connect/google")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_allowed"
        assert "set-cookie" not in response.headers
        status = meera.get("/api/v1/mail/status").json()
        assert (status["connected"], status["can_connect"]) == (False, False)


def test_co_mail_01_empty_founders_list_lets_nobody_connect(
    world: World, google: FakeGoogle
) -> None:
    with mail_client("ravi@example.com", google, gmail_allowed_emails="") as client:
        response = client.post("/api/v1/mail/connect/google")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "not_allowed"


def test_co_mail_01_without_google_settings_connect_is_503(
    world: World, google: FakeGoogle
) -> None:
    with mail_client("ravi@example.com", google, google_client_secret=None) as client:
        response = client.post("/api/v1/mail/connect/google")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "not_configured"
        assert client.get("/api/v1/mail/status").json()["can_connect"] is False
        started = {"state": "x"}
        assert finish(client, started) == "/settings?mail_error=not_configured"


def test_co_mail_01_status_when_not_connected(ravi: TestClient) -> None:
    assert ravi.get("/api/v1/mail/status").json() == {
        "connected": False,
        "can_connect": True,
        "provider": None,
        "address": None,
        "scopes": [],
        "connected_at": None,
        "last_sync_at": None,
        "last_checked_at": None,
        "needs_reconnect": False,
        "paused": False,
        "drafts_enabled": False,
        "keep_mail": "until_deleted",
        "window_months": 24,
        "check_every_minutes": 15,
        "older_mail": None,
        "auto_move": False,
        "rejections_to_confirm": 10,
        "rejections_warmup_total": 10,
        "last_run": None,
        "skip_streak": 0,
        "reading_broken": False,
        "counts": {"messages": 0, "jobs": 0, "by_category": []},
        "auto_replies": {"allowed": False, "send_granted": False, "types": [], "hold_minutes": 10},
        "unknown_share": None,
        "accuracy": service.accuracy().model_dump(),
    }


def test_co_mail_01_disconnect_revokes_at_google_and_deletes(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    finish(ravi, start(ravi, google))
    assert ravi.delete("/api/v1/mail").status_code == 204
    assert google.revoked == [google.refresh_token]
    assert stored(admin_db, world) == []
    assert ravi.get("/api/v1/mail/status").json()["connected"] is False
    # Already gone: nothing to revoke, still 204.
    assert ravi.delete("/api/v1/mail").status_code == 204
    assert google.revoked == [google.refresh_token]


@pytest.mark.parametrize("down", [False, True], ids=["google_500", "google_unreachable"])
def test_co_mail_01_disconnect_deletes_even_when_google_revoke_fails(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World, down: bool
) -> None:
    finish(ravi, start(ravi, google))
    google.revoke_status, google.revoke_down = 500, down
    assert ravi.delete("/api/v1/mail").status_code == 204
    assert stored(admin_db, world) == []


def test_co_mail_01_co_ux_11_disconnect_with_delete_data_also_works(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    finish(ravi, start(ravi, google))
    response = ravi.delete("/api/v1/mail", params={"delete_data": "true"})
    assert response.status_code == 204
    assert google.revoked == [google.refresh_token]
    assert stored(admin_db, world) == []


def test_co_mail_01_disconnect_needs_the_csrf_token(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    finish(ravi, start(ravi, google))
    del ravi.headers["X-CSRF-Token"]
    assert ravi.delete("/api/v1/mail").json()["error"]["code"] == "csrf_failed"
    assert len(stored(admin_db, world)) == 1


def test_h7_another_workspace_cannot_see_or_remove_the_connection(
    ravi: TestClient, google: FakeGoogle, admin_db: str, world: World
) -> None:
    finish(ravi, start(ravi, google))
    with mail_client("meera@example.com", google) as meera:
        assert meera.get("/api/v1/mail/status").json()["connected"] is False
        assert meera.delete("/api/v1/mail").status_code == 204
    assert google.revoked == []
    assert len(stored(admin_db, world)) == 1
    assert ravi.get("/api/v1/mail/status").json()["connected"] is True


def refuse_scope(google: FakeGoogle) -> None:
    google.scope = "openid https://www.googleapis.com/auth/userinfo.email"


def refuse_address(google: FakeGoogle) -> None:
    google.email = "ravi.other@example.com"


def refuse_id_token(google: FakeGoogle) -> None:
    google.nonce = "not-the-nonce"


def refuse_no_refresh_token(google: FakeGoogle) -> None:
    google.refresh_token = ""


@pytest.mark.parametrize(
    ("spoil", "code", "revoked"),
    [
        pytest.param(refuse_scope, "scope_missing", "refresh", id="scope_missing"),
        pytest.param(refuse_address, "not_allowed", "refresh", id="not_allowed"),
        pytest.param(refuse_id_token, "bad_token", "refresh", id="bad_id_token"),
        pytest.param(refuse_no_refresh_token, "bad_token", "access", id="no_refresh_token"),
    ],
)
def test_co_mail_01_refused_after_the_swap_revokes_what_google_gave(
    ravi: TestClient,
    google: FakeGoogle,
    admin_db: str,
    world: World,
    spoil: Any,
    code: str,
    revoked: str,
) -> None:
    started = start(ravi, google)
    spoil(google)
    assert finish(ravi, started) == f"/settings?mail_error={code}"
    expected = google.refresh_token if revoked == "refresh" else "fake-access-token"
    assert google.revoked == [expected]
    assert stored(admin_db, world) == []


def test_co_mail_01_failed_revoke_after_a_refusal_is_only_logged(
    ravi: TestClient, google: FakeGoogle, caplog: Any
) -> None:
    caplog.set_level(logging.WARNING)
    started = start(ravi, google)
    refuse_scope(google)
    google.revoke_down = True
    assert finish(ravi, started) == "/settings?mail_error=scope_missing"
    assert "mail.revoke_failed" in caplog.text
    assert google.refresh_token not in caplog.text


def test_co_mail_01_unexpected_failure_goes_back_to_settings_and_clears_the_cookie(
    ravi: TestClient, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch, caplog: Any
) -> None:
    async def broken_save(*_: Any) -> None:
        raise psycopg.OperationalError("the database went away")

    monkeypatch.setattr(service, "save", broken_save)
    started = start(ravi, google)
    assert finish(ravi, started) == "/settings?mail_error=internal"
    assert google.revoked == [google.refresh_token]
    assert google.refresh_token not in caplog.text


def test_co_mail_01_a_programming_error_is_not_swallowed(
    ravi: TestClient, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def buggy_save(*_: Any) -> None:
        raise TypeError("a bug, not a known failure")

    monkeypatch.setattr(service, "save", buggy_save)
    started = start(ravi, google)
    with pytest.raises(TypeError, match="a bug"):
        ravi.get(CALLBACK, params={"code": "fake-code", "state": started["state"]})


def test_co_mail_01_a_sign_in_flow_cookie_does_not_pass_as_a_gmail_one(
    ravi: TestClient, google: FakeGoogle
) -> None:
    response = ravi.get("/auth/google/start", follow_redirects=False)
    query = parse_qs(urlsplit(response.headers["location"]).query)
    sign_in_cookie = ravi.cookies["__Host-google"]
    ravi.cookies.set("__Host-gmail", sign_in_cookie, domain="testserver.local", path="/")
    assert finish(ravi, {"state": query["state"][0]}) == "/settings?mail_error=bad_state"
    assert google.forms == []


def test_co_mail_01_a_gmail_flow_cookie_does_not_pass_as_a_sign_in_one(
    ravi: TestClient, google: FakeGoogle
) -> None:
    started = start(ravi, google)
    ravi.cookies.set(
        "__Host-google", ravi.cookies["__Host-gmail"], domain="testserver.local", path="/"
    )
    response = ravi.get(
        "/auth/google/callback",
        params={"code": "fake-code", "state": started["state"]},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/sign-in?error=bad_state"
    assert google.forms == []

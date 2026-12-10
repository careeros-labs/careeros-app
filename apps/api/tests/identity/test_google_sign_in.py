"""Sign in with Google: the redirect pair, the ID token checks, linking by Google's subject id.

Google is faked: an injected HTTP client answers the token and key requests, and ID tokens are
signed with an RSA key made here. Nothing goes over the network.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx2
import psycopg
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

CLIENT_ID = "test-client.apps.googleusercontent.com"
CLIENT_SECRET = "test-only-google-secret"  # noqa: S105 (fake, tests only)
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (an address, not a secret)
CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
KID = "test-kid-1"
ALLOWED = "ravi@example.com,meera@example.com,priya@example.com,arjun@example.com,zoya@example.com"
# Priya's one Google account: a second subject for her address would be another Google account.
PRIYA_SUB = f"g-priya-{secrets.token_hex(8)}"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def jwt(header: dict[str, Any], claims: dict[str, Any], key: rsa.RSAPrivateKey | None) -> str:
    signing = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
    if header["alg"] == "HS256":
        signature = hmac.new(CLIENT_SECRET.encode(), signing.encode(), hashlib.sha256).digest()
    elif key is None:
        signature = b""
    else:
        signature = key.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing}.{b64(signature)}"


def public_jwk(key: rsa.RSAPrivateKey, kid: str) -> dict[str, str]:
    numbers = key.public_key().public_numbers()
    n = numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")
    e = numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")
    return {"kty": "RSA", "alg": "RS256", "use": "sig", "kid": kid, "n": b64(n), "e": b64(e)}


class FakeGoogle:
    def __init__(self) -> None:
        self.id_token = ""
        self.forms: list[dict[str, str]] = []
        self.cert_calls = 0

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET" and str(request.url) == CERTS_URL:
            self.cert_calls += 1
            return httpx2.Response(200, json={"keys": [public_jwk(KEY, KID)]})
        if request.method == "POST" and str(request.url) == TOKEN_URL:
            self.forms.append(dict(parse_qsl(request.content.decode())))
            body = {"id_token": self.id_token, "access_token": "fake", "token_type": "Bearer"}
            return httpx2.Response(200, json=body)
        return httpx2.Response(404)


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


def make_client(google: FakeGoogle, **changes: Any) -> TestClient:
    values: dict[str, Any] = {
        "env": "dev",
        "database_url": as_role("careeros_app"),
        "secret_key": SecretStr("test-only-secret"),
        "data_key": DATA_KEY,
        "allowed_emails": ALLOWED,
        "public_url": "https://careeros.example",
        "google_client_id": CLIENT_ID,
        "google_client_secret": SecretStr(CLIENT_SECRET),
    }
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(google.handle))
    app = create_app(Settings(**(values | changes)), MemoryMailer(), google_http=http)
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(world: World, google: FakeGoogle) -> Iterator[TestClient]:
    with make_client(google) as c:
        yield c


def start(client: TestClient, next_path: str = "/jobs") -> dict[str, str]:
    response = client.get("/auth/google/start", params={"next": next_path}, follow_redirects=False)
    assert response.status_code == 302, response.text
    query = parse_qs(urlsplit(response.headers["location"]).query)
    return {name: values[0] for name, values in query.items()}


def claims_for(started: dict[str, str], **changes: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "azp": CLIENT_ID,
        "sub": PRIYA_SUB,
        "email": "priya@example.com",
        "email_verified": True,
        "iat": now,
        "exp": now + 300,
        "nonce": started["nonce"],
    }
    return claims | changes


def finish(
    client: TestClient,
    google: FakeGoogle,
    started: dict[str, str],
    header: dict[str, Any] | None = None,
    key: rsa.RSAPrivateKey | None = KEY,
    **changes: Any,
) -> httpx2.Response:
    google.id_token = jwt(
        header or {"alg": "RS256", "kid": KID}, claims_for(started, **changes), key
    )
    return client.get(
        "/auth/google/callback",
        params={"code": "fake-code", "state": started["state"]},
        follow_redirects=False,
    )


def test_co_adm_01_google_start_redirects_with_pkce_state_nonce_and_only_openid_email(
    client: TestClient,
) -> None:
    response = client.get("/auth/google/start", params={"next": "/jobs"}, follow_redirects=False)
    assert response.status_code == 302
    url = urlsplit(response.headers["location"])
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "accounts.google.com",
        "/o/oauth2/v2/auth",
    )
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert query["response_type"] == "code"
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == "https://careeros.example/auth/google/callback"
    assert query["scope"] == "openid email"
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 32
    assert len(query["nonce"]) >= 32
    assert query["prompt"] == "select_account"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-google=")
    for part in ("HttpOnly", "Secure", "Path=/", "SameSite=lax", "Max-Age=600"):
        assert part in cookie
    assert "Domain" not in cookie
    assert CLIENT_SECRET not in response.headers["location"]


def test_co_adm_01_google_callback_signs_in_sets_cookies_and_goes_to_next(
    client: TestClient, google: FakeGoogle
) -> None:
    started = start(client, "/jobs?saved=1")
    response = finish(client, google, started)
    assert response.status_code == 302
    assert response.headers["location"] == "/jobs?saved=1"
    assert "__Host-session" in client.cookies
    assert "__Host-csrf" in client.cookies
    assert "__Host-google" not in client.cookies
    form = google.forms[-1]
    assert form["grant_type"] == "authorization_code"
    assert form["code"] == "fake-code"
    assert form["client_id"] == CLIENT_ID
    assert form["client_secret"] == CLIENT_SECRET
    assert form["redirect_uri"] == "https://careeros.example/auth/google/callback"
    challenge = b64(hashlib.sha256(form["code_verifier"].encode()).digest())
    assert challenge == started["code_challenge"]
    me = client.get("/api/v1/me").json()
    assert me["email"] == "priya@example.com"
    assert me["flags"]["google_sign_in"] is True


def test_co_adm_01_google_wrong_or_missing_state_is_refused(
    client: TestClient, google: FakeGoogle
) -> None:
    started = start(client)
    response = finish(client, google, started | {"state": "not-the-state"})
    assert response.headers["location"] == "/sign-in?error=bad_state"
    assert "__Host-session" not in client.cookies
    client.cookies.clear()
    response = finish(client, google, started)
    assert response.headers["location"] == "/sign-in?error=bad_state"
    assert "__Host-session" not in client.cookies


def test_co_adm_01_google_denied_consent_goes_back_to_sign_in(client: TestClient) -> None:
    started = start(client)
    response = client.get(
        "/auth/google/callback",
        params={"error": "access_denied", "state": started["state"]},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/sign-in?error=denied"


@pytest.mark.parametrize(
    ("header", "key", "changes"),
    [
        pytest.param(None, KEY, {"aud": "someone-else.apps.googleusercontent.com"}, id="aud"),
        pytest.param(None, KEY, {"aud": [CLIENT_ID, "other"]}, id="aud_list"),
        pytest.param(None, KEY, {"iss": "https://evil.example"}, id="iss"),
        pytest.param(None, KEY, {"exp": int(time.time()) - 60}, id="expired"),
        pytest.param(None, KEY, {"nonce": "another-nonce"}, id="nonce"),
        pytest.param(None, KEY, {"email_verified": False}, id="unverified"),
        pytest.param(None, KEY, {"email_verified": "true"}, id="verified_as_text"),
        pytest.param({"alg": "RS256", "kid": "unknown-kid"}, KEY, {}, id="unknown_kid"),
        pytest.param({"alg": "none", "kid": KID}, None, {}, id="alg_none"),
        pytest.param({"alg": "HS256", "kid": KID}, None, {}, id="alg_hs256"),
        pytest.param(None, OTHER_KEY, {}, id="wrong_signature"),
    ],
)
def test_co_adm_01_google_bad_id_token_is_refused(
    client: TestClient,
    google: FakeGoogle,
    header: dict[str, Any] | None,
    key: rsa.RSAPrivateKey | None,
    changes: dict[str, Any],
) -> None:
    started = start(client)
    response = finish(client, google, started, header, key, **changes)
    assert response.status_code == 302
    assert response.headers["location"] == "/sign-in?error=bad_token"
    assert "__Host-session" not in client.cookies


def test_co_adm_01_google_links_a_magic_link_user_by_email_then_by_subject(
    client: TestClient, google: FakeGoogle, world: World
) -> None:
    subject = f"g-{secrets.token_hex(8)}"
    finish(client, google, start(client), sub=subject, email="Ravi@Example.com")
    assert client.get("/api/v1/me").json()["id"] == str(world.ravi.user_id)
    client.cookies.clear()
    # Ravi changes his Google address; the subject id still finds his account.
    response = finish(client, google, start(client), sub=subject, email="ravi.new@example.com")
    assert response.headers["location"] == "/jobs"
    me = client.get("/api/v1/me").json()
    assert me["id"] == str(world.ravi.user_id)
    assert me["email"] == "ravi@example.com"
    assert google.cert_calls == 1


def test_co_adm_01_google_email_not_on_the_list_is_refused_and_no_account_made(
    client: TestClient, google: FakeGoogle, admin_db: str
) -> None:
    response = finish(client, google, start(client), sub="g-stranger", email="stranger@example.com")
    assert response.headers["location"] == "/sign-in?error=not_allowed"
    assert "__Host-session" not in client.cookies
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT count(*) FROM users WHERE email = %s", ("stranger@example.com",)
        ).fetchone()
    assert found == (0,)


@pytest.mark.parametrize(
    "next_path",
    ["//evil.com", "https://evil.com", "/\\evil.com", "/\tevil.com", "javascript:alert(1)", ""],
)
def test_co_adm_01_google_next_outside_the_site_goes_to_today(
    client: TestClient, google: FakeGoogle, next_path: str
) -> None:
    response = finish(client, google, start(client, next_path))
    assert response.status_code == 302
    assert response.headers["location"] == "/"


def test_co_adm_01_google_not_configured_is_503_and_me_says_so(world: World) -> None:
    with signed_in_client("meera@example.com") as client:
        response = client.get("/auth/google/start", follow_redirects=False)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "not_configured"
        assert client.get("/api/v1/me").json()["flags"]["google_sign_in"] is False


def test_co_adm_01_google_callback_is_rate_limited_per_ip(world: World, google: FakeGoogle) -> None:
    # Its own secret key gives its own counter, so other tests' calls this minute do not count.
    secret = SecretStr(f"test-only-{secrets.token_hex(8)}")
    with make_client(google, secret_key=secret, limit_google_callback_per_ip=1) as client:
        started = start(client)
        assert finish(client, google, started).headers["location"] == "/jobs"
        client.cookies.clear()
        response = finish(client, google, start(client))
        assert response.headers["location"] == "/sign-in?error=rate_limited"
        assert "__Host-session" not in client.cookies


def links_of(admin_db: str, email: str) -> list[str]:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT i.subject FROM auth_identities i JOIN users u ON u.id = i.user_id"
            " WHERE u.email = %s AND i.provider = 'google'",
            (email,),
        ).fetchall()
    return [row[0] for row in rows]


def test_co_adm_01_google_second_account_with_the_same_address_is_refused(
    client: TestClient, google: FakeGoogle, admin_db: str
) -> None:
    first, second = f"g-{secrets.token_hex(8)}", f"g-{secrets.token_hex(8)}"
    finish(client, google, start(client), sub=first, email="meera@example.com")
    assert "__Host-session" in client.cookies
    client.cookies.clear()
    # Another Google account now holds Meera's address (say her employer gave it to someone else).
    response = finish(client, google, start(client), sub=second, email="meera@example.com")
    assert response.headers["location"] == "/sign-in?error=account_conflict"
    assert "__Host-session" not in client.cookies
    assert links_of(admin_db, "meera@example.com") == [first]


def test_co_adm_01_google_deleted_account_is_refused_by_subject(
    client: TestClient, google: FakeGoogle, admin_db: str
) -> None:
    subject = f"g-{secrets.token_hex(8)}"
    finish(client, google, start(client), sub=subject, email="arjun@example.com")
    assert "__Host-session" in client.cookies
    client.cookies.clear()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("UPDATE users SET deleted_at = now() WHERE email = 'arjun@example.com'")
    response = finish(client, google, start(client), sub=subject, email="arjun@example.com")
    assert response.headers["location"] == "/sign-in?error=account_conflict"
    assert "__Host-session" not in client.cookies


def test_co_adm_01_google_new_subject_for_an_account_being_deleted_is_refused(
    client: TestClient, google: FakeGoogle, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("INSERT INTO users (email, deleted_at) VALUES ('zoya@example.com', now())")
    subject = f"g-{secrets.token_hex(8)}"
    response = finish(client, google, start(client), sub=subject, email="zoya@example.com")
    assert response.headers["location"] == "/sign-in?error=account_conflict"
    assert "__Host-session" not in client.cookies
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT count(*) FROM users WHERE lower(email) = 'zoya@example.com'"
        ).fetchone()
    assert found == (1,)
    assert links_of(admin_db, "zoya@example.com") == []


@pytest.mark.parametrize("configured", [True, False])
def test_co_adm_01_auth_options_say_whether_google_is_on_without_sign_in(
    world: World, google: FakeGoogle, configured: bool
) -> None:
    unset = {} if configured else {"google_client_id": None, "google_client_secret": None}
    with make_client(google, **unset) as client:
        response = client.get("/api/v1/auth/options")
    assert response.status_code == 200
    assert response.json() == {"google": configured}
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


def test_co_adm_01_auth_options_need_both_google_settings(world: World, google: FakeGoogle) -> None:
    with make_client(google, google_client_secret=None) as client:
        assert client.get("/api/v1/auth/options").json() == {"google": False}

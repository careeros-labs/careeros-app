"""The browser extension signs in with OAuth 2.1 (code + PKCE S256) and saves jobs with its token.

Ravi is signed in to the web app; the extension opens /oauth/authorize, Ravi allows it, and the
extension swaps the code for tokens. Bearer requests carry no cookies, like the real extension.
"""

import base64
import hashlib
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx2 as httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import oauth
from careeros_api.platform.db import make_pool
from tests.conftest import World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

CLIENT = "careeros-extension"
REDIRECT = "https://abcdefghijklmnopabcdefghijklmnop.chromiumapp.org/cb"
VERIFIER = "ravi-extension-verifier-0123456789-abcdefghijklmnop"


def challenge(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )


def params(**changes: str | None) -> dict[str, str]:
    base: dict[str, str | None] = {
        "response_type": "code",
        "client_id": CLIENT,
        "redirect_uri": REDIRECT,
        "scope": "jobs:save fill:read",
        "state": "st-123",
        "code_challenge": challenge(VERIFIER),
        "code_challenge_method": "S256",
    }
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


@contextmanager
def ravi() -> Iterator[TestClient]:
    with signed_in_client("ravi@example.com", extension_redirects=REDIRECT) as client:
        yield client


def csrf_of(page: httpx.Response) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', page.text)
    assert match is not None, page.text
    return match.group(1)


def consent(client: TestClient, decision: str = "allow", **changes: str | None) -> httpx.Response:
    page = client.get("/oauth/authorize", params=params(**changes), follow_redirects=False)
    assert page.status_code == 200, page.text
    form = {**params(**changes), "csrf": csrf_of(page), "decision": decision}
    return client.post(
        "/oauth/authorize",
        data=form,
        headers={"Sec-Fetch-Site": "same-origin"},
        follow_redirects=False,
    )


def answer(response: httpx.Response) -> dict[str, str]:
    """The query of the redirect back to the extension."""
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(REDIRECT + "?"), location
    return {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}


def code_for(client: TestClient, scope: str = "jobs:save fill:read") -> str:
    return answer(consent(client, scope=scope))["code"]


def as_extension(client: TestClient) -> None:
    """The extension's own requests carry no cookies and no CSRF header."""
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)


def token(client: TestClient, **form: str) -> httpx.Response:
    return client.post("/oauth/token", data={"client_id": CLIENT, **form})


def exchange(client: TestClient, code: str, verifier: str = VERIFIER) -> httpx.Response:
    return token(
        client,
        grant_type="authorization_code",
        code=code,
        code_verifier=verifier,
        redirect_uri=REDIRECT,
    )


def save_job(client: TestClient, access: str, job_id: str) -> httpx.Response:
    return client.post(
        "/api/v1/applications",
        json={"job_id": job_id},
        headers={"Authorization": f"Bearer {access}"},
    )


def first_job(client: TestClient, marker: str) -> str:
    items = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    job_id: str = items[0]["id"]
    return job_id


def sha(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


@pytest.mark.anyio
async def test_co_ai_01_extension_signs_in_saves_a_job_refreshes_and_reuse_ends_it(
    ingest_pool: AsyncConnectionPool, world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    marker = await seed(ingest_pool)
    with ravi() as client:
        job_id = first_job(client, marker)
        sent_back = answer(consent(client))
        assert sent_back["state"] == "st-123"
        assert sent_back["iss"] == "http://localhost:8000"
        as_extension(client)
        first = exchange(client, sent_back["code"])
        assert first.status_code == 200, first.text
        assert first.headers["cache-control"] == "no-store"
        body = first.json()
        assert (body["token_type"], body["expires_in"]) == ("Bearer", 900)
        assert set(body["scope"].split()) == {"jobs:save", "fill:read"}

        saved = save_job(client, body["access_token"], job_id)
        assert saved.status_code == 201, saved.text
        assert save_job(client, body["access_token"], job_id).status_code == 200

        second = token(client, grant_type="refresh_token", refresh_token=body["refresh_token"])
        assert second.status_code == 200, second.text
        rotated = second.json()
        assert rotated["refresh_token"] != body["refresh_token"]
        assert save_job(client, rotated["access_token"], job_id).status_code == 200

        # The old refresh token comes back: someone copied it. The whole sign-in ends.
        reused = token(client, grant_type="refresh_token", refresh_token=body["refresh_token"])
        assert reused.status_code == 400
        assert reused.json()["error"] == "invalid_grant"
        dead = save_job(client, rotated["access_token"], job_id)
        assert dead.status_code == 401
        assert dead.json()["error"]["code"] == "unauthenticated"
        assert dead.headers["www-authenticate"] == 'Bearer error="invalid_token"'
        again = token(client, grant_type="refresh_token", refresh_token=rotated["refresh_token"])
        assert again.json()["error"] == "invalid_grant"
    secrets_seen = [sent_back["code"], VERIFIER, body["access_token"], body["refresh_token"]]
    secrets_seen += [rotated["access_token"], rotated["refresh_token"]]
    assert not [s for s in secrets_seen if s in caplog.text]


def test_co_ai_01_metadata_describes_the_authorization_server(world: World) -> None:
    with ravi() as client:
        meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == "http://localhost:8000"
    endpoints = [meta[f"{name}_endpoint"] for name in ("authorization", "token", "revocation")]
    assert endpoints == [
        f"http://localhost:8000/oauth/{p}" for p in ("authorize", "token", "revoke")
    ]
    assert meta["response_types_supported"] == ["code"]
    assert meta["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["token_endpoint_auth_methods_supported"] == ["none"]
    assert set(meta["scopes_supported"]) == {
        "jobs:save",
        "fill:read",
        "fill:write",
        "runs:needs_you",
    }


def test_co_ai_01_wrong_verifier_is_invalid_grant(world: World) -> None:
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        wrong = exchange(client, code, verifier="meera-guessed-verifier-0123456789-abcdefghijkl")
    assert wrong.status_code == 400
    assert wrong.json()["error"] == "invalid_grant"
    assert wrong.headers["cache-control"] == "no-store"


def test_co_ai_01_plain_pkce_is_refused(world: World) -> None:
    with ravi() as client:
        response = client.get(
            "/oauth/authorize",
            params=params(code_challenge_method="plain", code_challenge=VERIFIER),
            follow_redirects=False,
        )
    sent_back = answer(response)
    assert sent_back["error"] == "invalid_request"
    assert sent_back["state"] == "st-123"
    assert "code" not in sent_back


def test_co_ai_01_missing_pkce_is_refused(world: World) -> None:
    with ravi() as client:
        response = client.get(
            "/oauth/authorize", params=params(code_challenge=None), follow_redirects=False
        )
    assert answer(response)["error"] == "invalid_request"


def test_co_ai_01_a_code_works_once_and_reuse_ends_what_it_gave(world: World) -> None:
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        first = exchange(client, code)
        assert first.status_code == 200
        again = exchange(client, code)
        access = first.json()["access_token"]
        after = client.post(
            "/api/v1/applications",
            json={"job_id": "00000000-0000-7000-8000-000000000000"},
            headers={"Authorization": f"Bearer {access}"},
        )
    assert again.json()["error"] == "invalid_grant"
    assert after.status_code == 401  # RFC 6749 §4.1.2: tokens from a reused code are revoked


@pytest.mark.anyio
async def test_co_ai_01_two_redemptions_at_once_only_one_wins(world: World) -> None:
    with ravi() as client:
        code = code_for(client)
    pool = make_pool(as_role("careeros_app"), max_size=2)
    await pool.open()
    results: list[str] = []

    async def redeem() -> None:
        try:
            await oauth.exchange_code(pool, code, VERIFIER, REDIRECT)
            results.append("won")
        except oauth.OAuthError as exc:
            results.append(exc.error)

    try:
        async with anyio.create_task_group() as group:
            group.start_soon(redeem)
            group.start_soon(redeem)
    finally:
        await pool.close()
    assert sorted(results) == ["invalid_grant", "won"]


def test_co_ai_01_expired_code_is_invalid_grant(world: World, admin_db: str) -> None:
    with ravi() as client:
        code = code_for(client)
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE oauth_codes SET expires_at = now() - interval '1 second'"
                " WHERE code_hash = %s",
                (sha(code),),
            )
        as_extension(client)
        late = exchange(client, code)
    assert late.json()["error"] == "invalid_grant"


def test_co_ai_01_wrong_redirect_is_shown_on_the_page_never_redirected(world: World) -> None:
    with ravi() as client:
        response = client.get(
            "/oauth/authorize",
            params=params(redirect_uri="https://evil.example/cb"),
            follow_redirects=False,
        )
    assert response.status_code == 400
    assert "location" not in response.headers
    assert "evil.example" not in response.headers.get("content-security-policy", "")
    assert "address" in response.text


def test_co_ai_01_unknown_client_is_shown_on_the_page(world: World) -> None:
    with ravi() as client:
        response = client.get(
            "/oauth/authorize", params=params(client_id="evil-app"), follow_redirects=False
        )
    assert response.status_code == 400
    assert "location" not in response.headers


def test_co_ai_01_no_extension_redirects_configured_refuses_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.get("/oauth/authorize", params=params(), follow_redirects=False)
    assert response.status_code == 400
    assert "location" not in response.headers


def test_co_ai_01_scope_not_allowed_is_invalid_scope(world: World) -> None:
    with ravi() as client:
        response = client.get(
            "/oauth/authorize", params=params(scope="jobs:save admin:*"), follow_redirects=False
        )
    assert answer(response)["error"] == "invalid_scope"


def test_co_ai_01_deny_sends_access_denied_with_state(world: World) -> None:
    with ravi() as client:
        sent_back = answer(consent(client, decision="deny"))
    assert sent_back["error"] == "access_denied"
    assert sent_back["state"] == "st-123"
    assert "code" not in sent_back


def test_co_ai_01_not_signed_in_shows_a_link_to_the_web_sign_in(world: World) -> None:
    with ravi() as client:
        client.cookies.clear()
        response = client.get("/oauth/authorize", params=params(), follow_redirects=False)
    assert response.status_code == 200
    assert "location" not in response.headers
    assert 'href="http://localhost:5173/sign-in"' in response.text
    assert 'name="csrf"' not in response.text


def test_co_ai_01_consent_page_escapes_hostile_state_and_is_locked_down(world: World) -> None:
    hostile = '"><script>alert(1)</script>'
    with ravi() as client:
        page = client.get("/oauth/authorize", params=params(state=hostile), follow_redirects=False)
    assert page.status_code == 200
    assert "<script" not in page.text
    assert "&lt;script&gt;" in page.text
    assert "Save job pages" in page.text
    assert "abcdefghijklmnopabcdefghijklmnop.chromiumapp.org" in page.text
    csp = page.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "form-action 'self'" in csp
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["cache-control"] == "no-store"


def test_co_ai_01_consent_without_csrf_is_refused(world: World) -> None:
    with ravi() as client:
        response = client.post(
            "/oauth/authorize",
            data={**params(), "decision": "allow"},
            headers={"Sec-Fetch-Site": "same-origin"},
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert "location" not in response.headers


def test_co_ai_01_consent_from_another_site_is_refused(world: World) -> None:
    with ravi() as client:
        page = client.get("/oauth/authorize", params=params(), follow_redirects=False)
        response = client.post(
            "/oauth/authorize",
            data={**params(), "csrf": csrf_of(page), "decision": "allow"},
            headers={"Sec-Fetch-Site": "cross-site"},
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert "location" not in response.headers


def test_co_ai_01_insufficient_scope_is_403_with_the_header(world: World) -> None:
    with ravi() as client:
        code = code_for(client, scope="fill:read")
        as_extension(client)
        access = exchange(client, code).json()["access_token"]
        response = save_job(client, access, "00000000-0000-7000-8000-000000000000")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "insufficient_scope"
    assert response.headers["www-authenticate"] == (
        'Bearer error="insufficient_scope", scope="jobs:save"'
    )


def test_co_ai_01_no_token_is_401_with_bearer_challenge(world: World) -> None:
    with ravi() as client:
        as_extension(client)
        response = client.post(
            "/api/v1/applications",
            json={"job_id": "00000000-0000-7000-8000-000000000000"},
            headers={"Authorization": "Basic cmF2aQ=="},
        )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_co_ai_01_token_and_cookie_together_are_refused(world: World) -> None:
    with ravi() as client:
        code = code_for(client)
        cookies = dict(client.cookies)
        as_extension(client)
        access = exchange(client, code).json()["access_token"]
        client.cookies.update(cookies)
        response = save_job(client, access, "00000000-0000-7000-8000-000000000000")
    assert response.status_code == 401


def test_co_ai_01_revoked_token_is_dead(world: World) -> None:
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        tokens = exchange(client, code).json()
        revoked = client.post("/oauth/revoke", data={"token": tokens["refresh_token"]})
        unknown = client.post("/oauth/revoke", data={"token": "never-issued"})
        response = save_job(client, tokens["access_token"], "00000000-0000-7000-8000-000000000000")
        refresh = token(client, grant_type="refresh_token", refresh_token=tokens["refresh_token"])
    assert (revoked.status_code, unknown.status_code) == (200, 200)
    assert response.status_code == 401
    assert refresh.json()["error"] == "invalid_grant"


def test_co_ai_01_expired_access_token_is_401(world: World, admin_db: str) -> None:
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        access = exchange(client, code).json()["access_token"]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE oauth_tokens SET expires_at = now() - interval '1 second'"
                " WHERE token_hash = %s",
                (sha(access),),
            )
        response = save_job(client, access, "00000000-0000-7000-8000-000000000000")
    assert response.status_code == 401


def test_co_ai_01_codes_and_tokens_are_stored_only_as_hashes(world: World, admin_db: str) -> None:
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        tokens = exchange(client, code).json()
    with psycopg.connect(admin_db) as conn:
        dump = " ".join(
            str(row)
            for table in ("oauth_codes", "oauth_tokens", "oauth_grants")
            for row in conn.execute(
                sql.SQL("SELECT * FROM {}").format(sql.Identifier(table))
            ).fetchall()
        )
        hashes = {
            bytes(r[0]) for r in conn.execute("SELECT token_hash FROM oauth_tokens").fetchall()
        }
        code_hashes = {
            bytes(r[0]) for r in conn.execute("SELECT code_hash FROM oauth_codes").fetchall()
        }
    for secret in (code, tokens["access_token"], tokens["refresh_token"]):
        assert secret not in dump
    assert {sha(tokens["access_token"]), sha(tokens["refresh_token"])} <= hashes
    assert sha(code) in code_hashes


def test_co_ai_01_token_endpoint_errors_follow_rfc_6749(world: World) -> None:
    with ravi() as client:
        as_extension(client)
        wrong_client = client.post(
            "/oauth/token", data={"client_id": "evil-app", "grant_type": "refresh_token"}
        )
        unsupported = token(client, grant_type="client_credentials")
        missing = token(client, grant_type="authorization_code")
        doubled = client.post(
            "/oauth/token",
            content=f"client_id={CLIENT}&grant_type=refresh_token&grant_type=refresh_token",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        as_json = client.post("/oauth/token", json={"client_id": CLIENT})
    assert wrong_client.json()["error"] == "invalid_client"
    assert unsupported.json()["error"] == "unsupported_grant_type"
    assert missing.json()["error"] == "invalid_request"
    assert doubled.json()["error"] == "invalid_request"
    assert as_json.json()["error"] == "invalid_request"
    for response in (wrong_client, unsupported, missing, doubled, as_json):
        assert response.status_code == 400
        assert set(response.json()) == {"error", "error_description"}

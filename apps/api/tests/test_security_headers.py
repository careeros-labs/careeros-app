import base64
import hashlib
from pathlib import Path

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from careeros_api import main
from careeros_api.security_headers import SecurityHeaders, cache_rule
from careeros_api.settings import Settings

INLINE_SCRIPT = "window.__reactRouterContext = {};"
RULES = (
    "default-src 'self'",
    "style-src 'self'",
    "img-src 'self' data:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "object-src 'none'",
    # No page code may write HTML or script URLs into the DOM; the one policy allows only /sw.js.
    "require-trusted-types-for 'script'",
    "trusted-types service-worker",
)
PAGES = ("/", "/jobs/123", "/api/v1/health", "/api/v1/nope", "/assets/app.js", "/assets/nope.js")


def csp_directives(csp: str) -> set[str]:
    return {part.strip() for part in csp.split(";")}


def make_client(web_dir: Path, env: str) -> TestClient:
    (web_dir / "index.html").write_text(
        f'<html><script>{INLINE_SCRIPT}</script><script src="/assets/app.js"></script></html>'
    )
    (web_dir / "assets").mkdir()
    (web_dir / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()
    app.include_router(main.router)
    main.mount_web(app, web_dir)
    app.add_middleware(SecurityHeaders, env=env, web_dir=web_dir)
    return TestClient(app)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return make_client(tmp_path, "dev")


def test_every_answer_gets_the_security_headers(client: TestClient) -> None:
    for path in PAGES:
        headers = client.get(path).headers
        directives = csp_directives(headers["content-security-policy"])
        for rule in RULES:
            assert rule in directives, (path, rule)
        assert headers["x-content-type-options"] == "nosniff", path
        assert headers["x-frame-options"] == "DENY", path
        assert headers["referrer-policy"] == "strict-origin-when-cross-origin", path
        assert headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()", path
        assert headers["cross-origin-opener-policy"] == "same-origin", path


def test_scripts_only_from_our_origin_plus_the_inline_ones_in_index_html(
    client: TestClient,
) -> None:
    digest = base64.b64encode(hashlib.sha256(INLINE_SCRIPT.encode()).digest()).decode()
    csp = client.get("/").headers["content-security-policy"]
    assert f"script-src 'self' 'sha256-{digest}'" in csp_directives(csp)
    assert "unsafe" not in csp


def test_https_rules_only_outside_dev(client: TestClient, tmp_path: Path) -> None:
    dev = client.get("/").headers
    assert "strict-transport-security" not in dev
    assert "upgrade-insecure-requests" not in csp_directives(dev["content-security-policy"])
    (tmp_path / "production").mkdir()
    production = make_client(tmp_path / "production", "production")
    for path in PAGES:
        headers = production.get(path).headers
        assert headers["strict-transport-security"] == "max-age=31536000"
        assert "upgrade-insecure-requests" in csp_directives(headers["content-security-policy"])


def test_cache_rules(client: TestClient) -> None:
    def cache(path: str) -> str:
        return client.get(path).headers["cache-control"]

    assert cache("/api/v1/health") == "no-store"
    assert cache("/api/v1/nope") == "no-store"
    assert cache("/auth/nope") == "no-store"
    assert cache("/assets/app.js") == "public, max-age=31536000, immutable"
    assert cache("/assets/nope.js") == "no-cache"  # a missing file is never cached for a year
    assert cache("/") == "no-cache"
    assert cache("/jobs/123") == "no-cache"
    # The service worker and the install files: a new deploy must reach people at once.
    for path in ("/sw.js", "/manifest.webmanifest", "/offline.html"):
        assert cache_rule(path, 200) == "no-cache", path


def test_the_real_app_sends_the_headers() -> None:
    headers = TestClient(main.app).get("/api/v1/health").headers
    assert headers["content-security-policy"].startswith("default-src 'self'")
    assert headers["cache-control"] == "no-store"


def test_dev_api_docs_page_keeps_working_without_the_csp() -> None:
    dev_app = main.create_app(Settings(env="dev"))
    assert "content-security-policy" not in TestClient(dev_app).get("/docs").headers


def test_an_unhandled_error_still_gets_the_headers_and_no_details() -> None:
    app = FastAPI()

    @app.get("/api/v1/boom")
    def boom() -> None:
        raise RuntimeError("secret detail from Example Bank")

    app.add_middleware(SecurityHeaders, env="production", web_dir=None)
    response = TestClient(app, raise_server_exceptions=False).get("/api/v1/boom")
    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert "content-security-policy" in response.headers
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["strict-transport-security"] == "max-age=31536000"
    assert response.headers["cache-control"] == "no-store"
    with pytest.raises(RuntimeError):  # still raised after the answer, so the server logs it
        TestClient(app).get("/api/v1/boom")


def test_a_route_keeps_its_own_headers_and_gets_the_missing_ones() -> None:
    own_csp = "default-src 'self'; form-action 'self' https://example.chromiumapp.org"
    app = FastAPI()

    @app.get("/oauth/consent")
    def consent() -> Response:
        # Mixed case on purpose: header names are case-insensitive.
        return Response("consent", headers={"Content-Security-Policy": own_csp})

    @app.get("/oauth/plain")
    def plain() -> Response:
        return Response("plain")

    app.add_middleware(SecurityHeaders, env="dev", web_dir=None)
    client = TestClient(app)
    consent_answer = client.get("/oauth/consent")
    assert consent_answer.headers.get_list("content-security-policy") == [own_csp]
    assert consent_answer.headers["x-content-type-options"] == "nosniff"
    assert consent_answer.headers["x-frame-options"] == "DENY"
    plain_csp = client.get("/oauth/plain").headers["content-security-policy"]
    assert plain_csp.startswith("default-src 'self'; script-src 'self'")

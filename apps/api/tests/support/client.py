"""A signed-in test client for API tests."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx2
import psycopg
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo
from pydantic import SecretStr

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.platform.net.fetch import Resolver, resolve
from careeros_api.settings import Settings
from tests.conftest import ADMIN_URL, DATA_KEY, LEGAL_LOG_KEY, TEST_DB, as_role


@contextmanager
def signed_in_client(
    email: str,
    extension_redirects: str = "",
    *,
    accept: bool = True,
    google_http: httpx2.AsyncClient | None = None,
    page_http: httpx2.AsyncClient | None = None,
    page_resolver: Resolver = resolve,
    **changes: Any,
) -> Iterator[TestClient]:
    """accept=False leaves a new person at the 18+ / terms question, for the gate's own tests.
    `changes` are more settings, such as a small rate limit; google_http is a fake Google."""
    mailer = MemoryMailer()
    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        queue_database_url=as_role("careeros_queue"),
        secret_key=SecretStr("test-only-secret"),
        data_key=DATA_KEY,
        legal_log_key=LEGAL_LOG_KEY,
        allowed_emails=email,
        extension_redirects=extension_redirects,
        **changes,
    )
    # Many tests sign in as the same person; clear old links so the 3-an-hour limit never bites.
    with psycopg.connect(make_conninfo(ADMIN_URL, dbname=TEST_DB), autocommit=True) as conn:
        conn.execute("DELETE FROM magic_link_tokens WHERE email = %s", (email,))
    with TestClient(
        create_app(settings, mailer, google_http, page_http, page_resolver),
        base_url="https://testserver",
    ) as client:
        client.post("/auth/email/start", json={"email": email})
        token = re.search(r"#token=(\S+)", mailer.sent[-1].body)
        assert token is not None
        verified = client.post("/auth/email/verify", json={"token": token.group(1)})
        assert verified.status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["__Host-csrf"]
        if accept and verified.json()["needs_acceptance"]:
            current = {"terms_version": settings.terms_version, "is_18_or_older": True}
            current["privacy_version"] = settings.privacy_version
            assert client.post("/api/v1/me/acceptance", json=current).status_code == 204
        yield client

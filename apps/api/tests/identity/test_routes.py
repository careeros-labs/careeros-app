"""Every endpoint needs a signed-in user unless it is on the short public list.

The walk follows the published contract, so hidden routes (include_in_schema=False) are not allowed:
every endpoint must be in the contract, which is also what the frontend client is built from.
"""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role

# unsubscribeFromAlerts: a mail program calls it with a token and no cookies (RFC 8058).
# getOAuthServerMetadata: RFC 8414 discovery, read before anyone signs in.
# showOAuthConsent, answerOAuthConsent: HTML pages that check the cookie themselves and show a
#   sign-in link instead of a 401 (a person sees them, not a script).
# getOAuthToken, revokeOAuthToken: the extension calls them with a code or token, no cookie.
# startGoogleSignIn, finishGoogleSignIn: the browser goes through them to sign in.
# getAuthOptions: the sign-in page asks which ways to sign in exist.
# finishGmailConnect: Google sends the browser back; it checks the cookie itself and goes back to
#   the settings page with mail_error=unauthenticated instead of a 401.
PUBLIC = {
    "getHealth",
    "startEmailSignIn",
    "verifyEmailSignIn",
    "unsubscribeFromAlerts",
    "getOAuthServerMetadata",
    "showOAuthConsent",
    "answerOAuthConsent",
    "getOAuthToken",
    "revokeOAuthToken",
    "startGoogleSignIn",
    "finishGoogleSignIn",
    "getAuthOptions",
    "finishGmailConnect",
    "reportAccessibilityBarrier",
}


@pytest.fixture
def app(world: World) -> FastAPI:
    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        secret_key=SecretStr("test-only-secret"),
        data_key=DATA_KEY,
    )
    return create_app(settings, MemoryMailer())


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, base_url="https://testserver") as c:
        yield c


def test_co_adm_01_every_non_public_route_needs_sign_in(app: FastAPI, client: TestClient) -> None:
    """Walks the published contract, so a new endpoint is checked the day it is added."""
    operations = [
        (method.upper(), path, operation["operationId"])
        for path, methods in app.openapi()["paths"].items()
        for method, operation in methods.items()
    ]
    assert {op_id for _, _, op_id in operations} >= PUBLIC
    for method, path, op_id in operations:
        if op_id in PUBLIC:
            continue
        concrete = path.replace("{", "").replace("}", "")
        response = client.request(method, concrete)
        assert response.status_code == 401, (method, path)
        assert response.json()["error"]["code"] == "unauthenticated"

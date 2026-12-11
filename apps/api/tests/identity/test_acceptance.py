"""New people confirm they are 18 or older and accept the terms and privacy notice first.

Until they do, every API route except /me, the acceptance itself and sign-out answers 403
acceptance_required, for the web session and for extension tokens alike. Everyone is fictional.
"""

from collections.abc import Iterator
from typing import Any, cast
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import app as api
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.identity.test_extension_sign_in import REDIRECT, as_extension, code_for, exchange
from tests.identity.test_routes import PUBLIC
from tests.support.client import signed_in_client

ACCEPT = "/api/v1/me/acceptance"
CURRENT = {
    "is_18_or_older": True,
    "terms_version": "draft-2026-12",
    "privacy_version": "draft-2026-12",
}
# Open before acceptance, so a new person can see the question, answer it, or leave.
EXEMPT = {"getMe", "acceptTerms", "signOut"}


@pytest.fixture
def newcomer(world: World) -> Iterator[TestClient]:
    email = f"newcomer-{uuid7().hex[-10:]}@example.com"
    with signed_in_client(email, extension_redirects=REDIRECT, accept=False) as client:
        yield client


def blocked(response: Any) -> bool:
    return bool(
        response.status_code == 403 and response.json()["error"]["code"] == "acceptance_required"
    )


def test_co_priv_01_new_person_is_asked_and_blocked(newcomer: TestClient) -> None:
    assert newcomer.get("/api/v1/me").json()["needs_acceptance"] is True
    assert blocked(newcomer.get("/api/v1/profiles"))
    assert blocked(newcomer.post("/api/v1/profiles", json={"name": "Data roles"}))


def test_co_priv_01_the_welcome_cannot_start_before_the_18_plus_answer(
    newcomer: TestClient, admin_db: str
) -> None:
    """The onboarding steps are refused until the sign-up answer is given and stored with a date."""
    assert blocked(newcomer.get("/api/v1/onboarding"))
    assert blocked(newcomer.patch("/api/v1/onboarding", json={"done": ["path"]}))
    assert newcomer.post(ACCEPT, json=CURRENT).status_code == 204
    done = newcomer.patch("/api/v1/onboarding", json={"done": ["path"]})
    assert done.status_code == 200
    assert done.json()["steps_done"] == ["path"]
    me = newcomer.get("/api/v1/me").json()
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT granted_at IS NOT NULL FROM consents"
            " WHERE user_id = %s AND purpose = 'age_18_or_older'",
            (me["id"],),
        ).fetchone()
    assert row == (True,)  # the date of the answer is stored


def test_co_priv_01_every_route_but_me_accept_and_sign_out_is_blocked(
    newcomer: TestClient,
) -> None:
    """Walks the published contract, so a new route is covered the day it is added."""
    app = cast(FastAPI, newcomer.app)
    operations = [
        (method.upper(), path, operation["operationId"])
        for path, methods in app.openapi()["paths"].items()
        for method, operation in methods.items()
    ]
    assert {op_id for _, _, op_id in operations} >= EXEMPT
    for method, path, op_id in operations:
        if op_id in PUBLIC or op_id in EXEMPT:
            continue
        concrete = path.replace("{", "").replace("}", "")
        assert blocked(newcomer.request(method, concrete)), (method, path)


def test_co_priv_01_extension_token_is_blocked_too(newcomer: TestClient) -> None:
    code = code_for(newcomer, scope="jobs:save")
    as_extension(newcomer)
    access = exchange(newcomer, code).json()["access_token"]
    saved = newcomer.post(
        "/api/v1/applications",
        json={"job_id": str(uuid7())},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert blocked(saved)


def test_co_priv_01_sign_out_works_before_accepting(newcomer: TestClient) -> None:
    assert newcomer.post("/auth/logout").status_code == 204
    assert newcomer.get("/api/v1/me").status_code == 401


def test_co_priv_01_acceptance_is_checked(newcomer: TestClient) -> None:
    under_18 = newcomer.post(ACCEPT, json=CURRENT | {"is_18_or_older": False})
    assert under_18.status_code == 422
    assert under_18.json()["error"]["code"] == "validation_failed"
    stale = newcomer.post(ACCEPT, json=CURRENT | {"terms_version": "draft-2026-01"})
    assert stale.status_code == 422
    assert stale.json()["error"]["details"] == {
        "terms_version": "draft-2026-12",
        "privacy_version": "draft-2026-12",
    }
    assert newcomer.post(ACCEPT, json=CURRENT | {"privacy_version": "old"}).status_code == 422
    no_csrf = newcomer.post(ACCEPT, json=CURRENT, headers={"X-CSRF-Token": ""})
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert newcomer.get("/api/v1/me").json()["needs_acceptance"] is True


def test_co_priv_01_accepting_opens_the_app_and_records_it(
    newcomer: TestClient, admin_db: str
) -> None:
    assert newcomer.post(ACCEPT, json=CURRENT).status_code == 204
    me = newcomer.get("/api/v1/me").json()
    assert me["needs_acceptance"] is False
    assert newcomer.get("/api/v1/profiles").status_code == 200
    with psycopg.connect(admin_db) as conn:
        age = conn.execute("SELECT age_confirmed_18 FROM users WHERE id = %s", (me["id"],))
        assert age.fetchone() == (True,)
        rows = conn.execute(
            "SELECT workspace_id, grantee, purpose, notice_version, channel, revoked_at"
            " FROM consents WHERE user_id = %s ORDER BY purpose",
            (me["id"],),
        ).fetchall()
    ws = UUID(me["workspace_id"])
    assert rows == [
        (ws, "careeros", "age_18_or_older", "draft-2026-12", "web", None),
        (ws, "careeros", "privacy", "draft-2026-12", "web", None),
        (ws, "careeros", "terms", "draft-2026-12", "web", None),
    ]


def test_co_priv_01_new_terms_ask_again(newcomer: TestClient) -> None:
    assert newcomer.post(ACCEPT, json=CURRENT).status_code == 204
    app = cast(FastAPI, newcomer.app)
    app.state.settings = app.state.settings.model_copy(update={"terms_version": "2027-02"})
    assert newcomer.get("/api/v1/me").json()["needs_acceptance"] is True
    assert blocked(newcomer.get("/api/v1/profiles"))
    assert newcomer.post(ACCEPT, json=CURRENT).status_code == 422
    assert newcomer.post(ACCEPT, json=CURRENT | {"terms_version": "2027-02"}).status_code == 204
    assert newcomer.get("/api/v1/profiles").status_code == 200


def test_co_priv_01_the_record_is_append_only(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rights = conn.execute(
            "SELECT has_table_privilege('careeros_app', 'consents', 'UPDATE'),"
            " has_table_privilege('careeros_app', 'consents', 'DELETE'),"
            " has_any_column_privilege('careeros_app', 'consents', 'UPDATE'),"
            " has_column_privilege('careeros_app', 'users', 'age_confirmed_18', 'UPDATE')"
        ).fetchone()
    assert rights == (False, False, False, False)


@pytest.mark.anyio
async def test_co_priv_01_app_cannot_change_or_forge_acceptance(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi, meera = world.ravi, world.meera
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute(
                "UPDATE consents SET notice_version = 'x' WHERE user_id = %s", (ravi.user_id,)
            )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute("DELETE FROM consents WHERE user_id = %s", (ravi.user_id,))
    # Meera cannot write an acceptance in Ravi's name.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=meera.user_id, workspace_id=meera.workspace_id) as c:
            await c.execute(
                "INSERT INTO consents (workspace_id, user_id, grantee, data_kind, purpose,"
                " notice_version, channel) VALUES (%s, %s, 'careeros', 'account', 'terms',"
                " 'draft-2026-12', 'web')",
                (meera.workspace_id, ravi.user_id),
            )


def test_co_priv_01_another_persons_acceptance_never_counts(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        assert ravi.get("/api/v1/me").json()["needs_acceptance"] is False
    email = f"newcomer-{uuid7().hex[-10:]}@example.com"
    with signed_in_client(email, accept=False) as stranger:
        assert stranger.get("/api/v1/me").json()["needs_acceptance"] is True
        assert blocked(stranger.get("/api/v1/profiles"))


def test_a13_every_counted_route_lists_429_in_the_contract() -> None:
    """Signed-in routes count toward the per-person minute limit, so the client must know 429."""
    missing = [
        operation["operationId"]
        for methods in api.openapi()["paths"].values()
        for operation in methods.values()
        if operation["operationId"] not in PUBLIC | EXEMPT and "429" not in operation["responses"]
    ]
    assert missing == []


def test_co_adm_01_me_heals_a_csrf_cookie_that_no_longer_matches(world: World) -> None:
    """After a dev restart with a new key the old CSRF cookie fails; the next /me replaces it."""
    with signed_in_client("heal@example.com", accept=False) as client:
        kept = client.get("/api/v1/me")
        domain = next(c.domain for c in client.cookies.jar if c.name == "__Host-csrf")
        client.cookies.delete("__Host-csrf")
        client.cookies.set("__Host-csrf", "signed-with-an-old-key", domain=domain)
        client.headers["X-CSRF-Token"] = "signed-with-an-old-key"
        refused = client.post("/api/v1/me/acceptance", json={})
        healed = client.get("/api/v1/me")
        client.headers["X-CSRF-Token"] = client.cookies["__Host-csrf"]
        settings = client.app.state.settings  # type: ignore[attr-defined]
        body = {"terms_version": settings.terms_version, "is_18_or_older": True}
        body["privacy_version"] = settings.privacy_version
        accepted = client.post("/api/v1/me/acceptance", json=body)
    assert "__Host-csrf" not in kept.headers.get("set-cookie", "")
    assert refused.json()["error"]["code"] == "csrf_failed"
    assert "__Host-csrf=" in healed.headers["set-cookie"]
    assert accepted.status_code == 204

"""The legal log: who did what, when and from where, with no content. Everyone is fictional.

Each wired action writes one row. The row holds IDs, an action name, a result and the caller's
address sealed with the legal log's own key; never an email, a name, a token or any other text.
"""

import base64
import csv
import hashlib
import io
import json
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from careeros_api import worker_main
from careeros_api.platform import crypto, legal_log
from careeros_api.platform.db import scoped_tx
from careeros_api.settings import Settings, get_settings
from tests.conftest import DATA_KEY, LEGAL_LOG_KEY, World, as_role
from tests.identity.test_extension_sign_in import REDIRECT, as_extension, code_for, exchange
from tests.support.client import signed_in_client

LEGAL_KEY = base64.b64decode(LEGAL_LOG_KEY.get_secret_value())
# What the test client's connection looks like to the app.
TEST_IP = b"testclient"
pytestmark = pytest.mark.anyio
SELECT_ROWS = (
    "SELECT id, at, actor_kind, actor_id, workspace_id, action, object_type, object_id, result,"
    " ip_enc, request_id FROM legal.legal_log WHERE {} = %s ORDER BY at, id"
)


def fresh_email() -> str:
    return f"zebra-{uuid7().hex[-10:]}@example.com"


def rows_where(admin_db: str, where: str, value: object) -> list[dict[str, Any]]:
    with psycopg.connect(admin_db, row_factory=dict_row) as conn:
        query = sql.SQL(SELECT_ROWS).format(sql.Identifier(where))
        found = conn.execute(query, (value,)).fetchall()
    return list(found)


def actions(rows: list[dict[str, Any]]) -> list[tuple[str, str, str | None]]:
    return [(r["action"], r["result"], r["object_type"]) for r in rows]


def me(client: TestClient) -> tuple[UUID, UUID]:
    body = client.get("/api/v1/me").json()
    return UUID(body["id"]), UUID(body["workspace_id"])


def ip_of(row: dict[str, Any], key: bytes = LEGAL_KEY) -> bytes:
    return crypto.unseal(key, bytes(row["ip_enc"]), legal_log.ip_ad(row["id"]))


def as_text(rows: list[dict[str, Any]]) -> str:
    return json.dumps(rows, default=str)


def test_co_priv_09_sign_in_acceptance_export_and_sign_out_write_one_row_each(
    world: World, admin_db: str
) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        user_id, workspace_id = me(client)
        secrets_seen = [client.cookies["__Host-session"], client.cookies["__Host-csrf"]]
        assert client.get("/api/v1/applications/export.csv").status_code == 200
        assert client.post("/auth/logout").status_code == 204
    rows = rows_where(admin_db, "actor_id", user_id)
    assert actions(rows) == [
        ("auth.sign_in", "ok", None),
        ("consent.given", "ok", "terms"),
        ("data.export", "ok", "applications"),
        ("auth.sign_out", "ok", None),
    ]
    assert {(r["actor_kind"], r["workspace_id"]) for r in rows} == {("user", workspace_id)}
    assert all(ip_of(r) == TEST_IP for r in rows)
    assert all(r["request_id"].startswith("req_") for r in rows)
    text = as_text(rows)
    for content in (email, email.split("@")[0], *secrets_seen):
        assert content not in text


def test_co_priv_09_a_bad_sign_in_link_is_one_failed_row_with_the_error_request_id(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.post("/auth/email/verify", json={"token": "zebra-not-a-real-link"})
    assert refused.status_code == 400
    request_id = refused.json()["error"]["request_id"]
    rows = rows_where(admin_db, "request_id", request_id)
    assert actions(rows) == [("auth.failed", "denied", None)]
    assert (rows[0]["actor_id"], rows[0]["workspace_id"]) == (None, None)
    assert ip_of(rows[0]) == TEST_IP
    assert "zebra-not-a-real-link" not in as_text(rows)


def test_co_priv_09_extension_grant_and_revoke_are_logged(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email(), extension_redirects=REDIRECT) as client:
        user_id, workspace_id = me(client)
        code = code_for(client)
        as_extension(client)
        tokens = exchange(client, code).json()
        assert client.post("/oauth/revoke", data={"token": tokens["refresh_token"]}).is_success
        assert client.post("/oauth/revoke", data={"token": "never-issued"}).is_success
    rows = [r for r in rows_where(admin_db, "actor_id", user_id) if r["action"].startswith("oauth")]
    assert actions(rows) == [
        ("oauth.grant", "ok", "oauth_grant"),
        ("oauth.revoke", "ok", "oauth_grant"),
    ]
    assert rows[0]["object_id"] == rows[1]["object_id"] is not None
    assert {r["workspace_id"] for r in rows} == {workspace_id}
    text = as_text(rows)
    for content in (code, tokens["access_token"], tokens["refresh_token"]):
        assert content not in text


def test_co_priv_09_unsubscribe_is_logged(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
    token = secrets.token_urlsafe(24)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO unsubscribe_tokens (token_hash, workspace_id, user_id)"
            " VALUES (%s, %s, %s)",
            (hashlib.sha256(token.encode()).digest(), workspace_id, user_id),
        )
    with signed_in_client(fresh_email()) as stranger:
        stranger.cookies.clear()
        assert stranger.post(f"/api/v1/notifications/unsubscribe?token={token}").status_code == 204
    rows = [
        r for r in rows_where(admin_db, "actor_id", user_id) if r["action"].startswith("alerts")
    ]
    assert actions(rows) == [("alerts.unsubscribe", "ok", "alerts")]
    assert token not in as_text(rows)


def test_co_priv_09_work_status_and_phone_consent_changes_are_logged(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        profile_id = client.post("/api/v1/profiles", json={"name": "Zebra roles"}).json()["id"]
        prefs = f"/api/v1/profiles/{profile_id}/preferences"
        contact = f"/api/v1/profiles/{profile_id}/contact"
        given = {"work_status": "green_card", "work_status_consent": True}
        assert client.put(prefs, json=given).status_code == 200
        assert client.put(prefs, json=given | {"skills": ["SQL"]}).status_code == 200
        assert client.put(prefs, json={}).status_code == 200
        assert client.put(prefs, json={}).status_code == 200
        phone = {"phone": "(312) 555-0142", "phone_consent": True}
        assert client.put(contact, json=phone).status_code == 200
        assert client.put(contact, json={}).status_code == 200
    rows = [r for r in rows_where(admin_db, "actor_id", user_id) if r["object_type"] != "terms"]
    rows = [r for r in rows if r["action"].startswith("consent")]
    assert actions(rows) == [
        ("consent.given", "ok", "work_status"),
        ("consent.withdrawn", "ok", "work_status"),
        ("consent.given", "ok", "phone"),
        ("consent.withdrawn", "ok", "phone"),
    ]
    assert {r["object_id"] for r in rows} == {UUID(profile_id)}
    text = as_text(rows)
    for content in ("green_card", "555-0142", "Zebra"):
        assert content not in text


def test_co_priv_09_the_app_may_only_add_rows(admin_db: str) -> None:
    with psycopg.connect(as_role("careeros_app"), autocommit=True) as conn:
        for statement in (
            "SELECT count(*) FROM legal.legal_log",
            "UPDATE legal.legal_log SET result = 'ok'",
            "DELETE FROM legal.legal_log",
            "INSERT INTO legal.legal_log (id, at, actor_kind, action, result)"
            " VALUES (uuidv7(), now() - interval '2 years', 'user', 'auth.sign_in', 'ok')",
            "SELECT legal.legal_log_sweep()",
            "SELECT * FROM legal.legal_log_export(now() - interval '1 day', now())",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)


def test_co_priv_09_rows_hold_no_free_text(admin_db: str) -> None:
    """The columns take only IDs and short names, so content cannot be written by mistake."""
    insert = (
        "INSERT INTO legal.legal_log (id, actor_kind, action, result, {}) VALUES (%s, 'user',"
        " 'auth.sign_in', 'ok', %s)"
    )
    with psycopg.connect(as_role("careeros_app"), autocommit=True) as conn:
        for column, value in (
            ("object_type", "Ravi Kumar resume"),
            ("request_id", "token=abc"),
            ("ip_enc", b"203.0.113.7"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute(sql.SQL(insert).format(sql.Identifier(column)), (uuid7(), value))
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO legal.legal_log (id, actor_kind, action, result)"
                " VALUES (%s, 'user', 'zebra@example.com', 'ok')",
                (uuid7(),),
            )


async def test_co_priv_09_rows_outlive_shredding_and_account_deletion(
    world: World,
    admin_db: str,
    app_pool: AsyncConnectionPool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, workspace_id = me(client)
    kek = crypto.load_kek(Settings(data_key=DATA_KEY))
    async with scoped_tx(app_pool, user_id=user_id, workspace_id=workspace_id) as conn:
        dek = await crypto.data_key(conn, kek, user_id)
        assert await crypto.shred(conn, user_id)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        # No account deletion is built yet: remove the person by hand, child rows first.
        for table in ("sessions", "memberships", "auth_identities"):
            query = sql.SQL("DELETE FROM {} WHERE user_id = %s").format(sql.Identifier(table))
            conn.execute(query, (user_id,))
        conn.execute("DELETE FROM workspaces WHERE id = %s", (workspace_id,))
        conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
    rows = rows_where(admin_db, "actor_id", user_id)
    assert actions(rows) == [("auth.sign_in", "ok", None), ("consent.given", "ok", "terms")]
    for wrong in (kek.key, dek):
        with pytest.raises(crypto.UnreadableError):
            ip_of(rows[0], wrong)
    assert ip_of(rows[0]) == TEST_IP
    use_founder_settings(monkeypatch)
    since = rows[0]["at"] - timedelta(seconds=1)
    await worker_main.run_legal_log_export(since, datetime.now(UTC) + timedelta(minutes=1), False)
    exported = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    mine = [r for r in exported if r["actor_id"] == str(user_id)]
    assert [(r["action"], r["ip"]) for r in mine] == [
        ("auth.sign_in", "testclient"),
        ("consent.given", "testclient"),
    ]


def use_founder_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """As on the server: the migrator login (conftest sets it) and the legal log's key."""
    monkeypatch.setenv("CAREEROS_LEGAL_LOG_KEY", LEGAL_LOG_KEY.get_secret_value())
    get_settings.cache_clear()


async def test_co_priv_09_cleanup_removes_rows_older_than_365_days(
    admin_db: str, queue_pool: AsyncConnectionPool
) -> None:
    old, kept = uuid7(), uuid7()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for row_id, age in ((old, "366 days"), (kept, "364 days")):
            conn.execute(
                "INSERT INTO legal.legal_log (id, at, actor_kind, action, result)"
                " VALUES (%s, now() - %s::interval, 'system', 'auth.sign_in', 'ok')",
                (row_id, age),
            )
    async with queue_pool.connection() as conn:
        assert await legal_log.sweep(conn) >= 1
    assert rows_where(admin_db, "id", old) == []
    assert len(rows_where(admin_db, "id", kept)) == 1


def test_co_priv_09_the_export_command_prints_json_and_is_itself_logged(
    world: World,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
    use_founder_settings(monkeypatch)
    since = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    until = (datetime.now(UTC) + timedelta(minutes=1)).isoformat()
    command = ["worker", "legal-log-export", "--since", since, "--until", until, "--json"]
    monkeypatch.setattr("sys.argv", command)
    worker_main.main()
    exported = json.loads(capsys.readouterr().out)
    mine = [r for r in exported if r["actor_id"] == str(user_id)]
    assert [(r["action"], r["ip"]) for r in mine] == [
        ("auth.sign_in", "testclient"),
        ("consent.given", "testclient"),
    ]
    with psycopg.connect(admin_db) as conn:
        found = conn.execute(
            "SELECT actor_kind, object_type, result FROM legal.legal_log"
            " WHERE action = 'admin.read' AND at >= %s",
            (since,),
        ).fetchall()
    assert ("staff", "legal_log", "ok") in found


def test_co_priv_09_a_failing_log_write_does_not_block_sign_in(
    world: World,
    admin_db: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def broken(*_: object) -> None:
        raise psycopg.OperationalError("legal log database is down")

    monkeypatch.setattr(legal_log, "_insert", broken)
    with caplog.at_level(logging.WARNING), signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
    assert rows_where(admin_db, "actor_id", user_id) == []
    failed = [r for r in caplog.records if r.getMessage() == "legal_log.write_failed"]
    assert {getattr(r, "action", None) for r in failed} == {"auth.sign_in", "consent.given"}


def test_co_priv_09_key_is_required_outside_dev_and_never_the_data_key() -> None:
    with pytest.raises(RuntimeError, match="CAREEROS_LEGAL_LOG_KEY"):
        legal_log.load_key(Settings(env="production", data_key=DATA_KEY))
    with pytest.raises(RuntimeError, match="CAREEROS_LEGAL_LOG_KEY"):
        legal_log.load_key(Settings(env="dev", data_key=DATA_KEY, legal_log_key=DATA_KEY))
    with pytest.raises(RuntimeError, match="CAREEROS_LEGAL_LOG_KEY"):
        legal_log.load_key(Settings(data_key=DATA_KEY, legal_log_key=SecretStr("short")))
    assert legal_log.load_key(Settings(data_key=DATA_KEY, legal_log_key=LEGAL_LOG_KEY)) == LEGAL_KEY
    assert len(legal_log.load_key(Settings(env="dev", data_key=DATA_KEY))) == 32

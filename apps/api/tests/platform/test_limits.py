"""Rate limits: sign-in and token calls per IP address (never one count shared by all), job capture
per person. Counters live in Postgres so every API process shares them.

Every test client of the other tests comes from one address, so tests/conftest.py raises the
limits for them; the tests here set their own small numbers and start from an empty table.
"""

import ipaddress
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast
from uuid import uuid7

import anyio
import httpx2 as httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from careeros_api.main import create_app
from careeros_api.platform import limits
from careeros_api.platform.db import make_pool
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.identity.test_acceptance import EXEMPT
from tests.identity.test_extension_sign_in import (
    CLIENT,
    REDIRECT,
    as_extension,
    code_for,
    exchange,
    ravi,
)
from tests.identity.test_routes import PUBLIC
from tests.jobs.test_capture import CAPTURE, new_marker, posting
from tests.support.client import signed_in_client

EMAIL = "ravi@example.com"
PEER = "198.51.100.7"
OTHER_PEER = "198.51.100.8"


DAY = 86400


@pytest.fixture(autouse=True)
def empty_counters(admin_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # Day-long windows, so a test never straddles the end of a minute and sees a fresh count.
    monkeypatch.setattr(limits, "MINUTE", DAY)
    monkeypatch.setattr(limits, "HOUR", DAY)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute("DELETE FROM rate_counters")
        conn.execute("DELETE FROM magic_link_tokens")


@contextmanager
def client_from(
    peer: str = PEER, mailer: MemoryMailer | None = None, **changes: Any
) -> Iterator[TestClient]:
    settings = Settings(
        env="dev",
        database_url=as_role("careeros_app"),
        secret_key=SecretStr("test-only-secret"),
        data_key=DATA_KEY,
        allowed_emails=EMAIL,
        **changes,
    )
    app = create_app(settings, mailer or MemoryMailer())
    with TestClient(app, base_url="https://testserver", client=(peer, 50000)) as client:
        yield client


def start(client: TestClient, email: str = EMAIL, forwarded: str = "") -> httpx.Response:
    headers = {"X-Forwarded-For": forwarded} if forwarded else {}
    return client.post("/auth/email/start", json={"email": email}, headers=headers)


def next_window(admin_db: str) -> None:
    """Moves every counter two days into the past, as if its window had ended."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE rate_counters SET window_start = window_start - interval '2 days',"
            " ends_at = ends_at - interval '2 days'"
        )


def assert_rate_limited(response: httpx.Response, window: int) -> None:
    assert response.status_code == 429, response.text
    assert response.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(response.headers["retry-after"]) <= window


def test_a13_sign_in_start_per_ip_answers_429_with_retry_after(world: World) -> None:
    with client_from(limit_email_start_per_ip=3) as client:
        assert [start(client).status_code for _ in range(3)] == [202, 202, 202]
        assert_rate_limited(start(client, "nobody@example.com"), DAY)


def test_a13_a_new_window_resets_the_count(world: World, admin_db: str) -> None:
    with client_from(limit_email_start_per_ip=1) as client:
        assert start(client).status_code == 202
        assert start(client).status_code == 429
        next_window(admin_db)
        assert start(client).status_code == 202


def test_a13_two_addresses_are_counted_apart(world: World) -> None:
    with client_from(PEER, limit_email_start_per_ip=1) as first:
        assert start(first).status_code == 202
        assert start(first).status_code == 429
    with client_from(OTHER_PEER, limit_email_start_per_ip=1) as second:
        assert start(second).status_code == 202


def test_a13_per_address_limit_still_answers_a_silent_202(world: World) -> None:
    mailer = MemoryMailer()
    with client_from(mailer=mailer, limit_email_start_per_ip=50) as client:
        assert [start(client).status_code for _ in range(5)] == [202] * 5
    assert len(mailer.sent) == 3


def test_a13_forwarded_header_is_ignored_without_trusted_proxies(world: World) -> None:
    with client_from(limit_email_start_per_ip=2) as client:
        assert start(client, forwarded="203.0.113.1").status_code == 202
        assert start(client, forwarded="203.0.113.2").status_code == 202
        assert start(client, forwarded="203.0.113.3").status_code == 429


def test_a13_forwarded_header_is_used_behind_a_trusted_proxy(world: World) -> None:
    with client_from("10.0.0.5", limit_email_start_per_ip=1, trusted_proxies="10.0.0.0/8") as c:
        assert start(c, forwarded="203.0.113.1").status_code == 202
        assert start(c, forwarded="203.0.113.2").status_code == 202
        # The client can write anything on the left; only what our proxy added counts.
        assert start(c, forwarded="203.0.113.9, 203.0.113.1").status_code == 429


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("198.51.100.7", None, "198.51.100.7"),
        ("198.51.100.7", "203.0.113.1", "198.51.100.7"),
        ("10.0.0.5", "203.0.113.1", "203.0.113.1"),
        ("10.0.0.5", "203.0.113.9, 203.0.113.1", "203.0.113.1"),
        ("10.0.0.5", "203.0.113.1, 10.0.0.7", "203.0.113.1"),
        ("10.0.0.5", None, "10.0.0.5"),
        ("10.0.0.5", "", "10.0.0.5"),
        ("10.0.0.5", "10.0.0.7, 10.0.0.6", "10.0.0.7"),
        ("10.0.0.5", "not-an-ip", "not-an-ip"),
        # One person usually holds a whole IPv6 /64, so it counts as one address.
        ("2001:db8:1:2:aaaa::1", None, "2001:db8:1:2::/64"),
        ("::ffff:198.51.100.7", None, "198.51.100.7"),
        (None, None, "unknown"),
    ],
)
def test_a13_client_address(peer: str | None, forwarded: str | None, expected: str) -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"),)
    assert limits.address_of(peer, forwarded, trusted) == expected


def test_a13_trusted_proxies_must_be_addresses_or_networks() -> None:
    with pytest.raises(ValueError, match="trusted_proxies"):
        Settings(trusted_proxies="10.0.0.0/8, proxy.example.com")


def test_a13_sign_in_verify_per_ip_slows_token_guessing(world: World) -> None:
    with client_from(limit_email_verify_per_ip=2) as client:
        guesses = [
            client.post("/auth/email/verify", json={"token": f"made-up-guess-{n:020}"})
            for n in range(3)
        ]
    assert [g.status_code for g in guesses[:2]] == [400, 400]
    assert_rate_limited(guesses[2], DAY)


def token_call(client: TestClient, client_id: str = CLIENT) -> httpx.Response:
    form = {"client_id": client_id, "grant_type": "refresh_token", "refresh_token": "made-up"}
    return client.post("/oauth/token", data=form)


def test_a13_oauth_token_per_ip_answers_slow_down(world: World) -> None:
    with client_from(limit_oauth_token_per_ip=2) as client:
        calls = [token_call(client) for _ in range(3)]
    assert [c.status_code for c in calls[:2]] == [400, 400]
    refused = calls[2]
    assert refused.status_code == 429
    assert refused.json()["error"] == "slow_down"
    assert 1 <= int(refused.headers["retry-after"]) <= DAY
    assert refused.headers["cache-control"] == "no-store"


def test_a13_oauth_token_has_no_limit_shared_by_all_callers(world: World) -> None:
    """One caller using up its own count must never block another person's token refresh."""
    with client_from(PEER, limit_oauth_token_per_ip=2) as first:
        assert [token_call(first).status_code for _ in range(3)] == [400, 400, 429]
    with client_from(OTHER_PEER, limit_oauth_token_per_ip=2) as second:
        assert [token_call(second).status_code for _ in range(2)] == [400, 400]


def test_a13_a_refresh_refused_for_speed_keeps_the_token_usable(world: World) -> None:
    """The limit is decided before the refresh token is looked at, so the extension may keep the
    token after a 429 and try again: it was not used, and trying again is not reuse."""
    with ravi() as signed_in:
        refresh = exchange(signed_in, code_for(signed_in)).json()["refresh_token"]
    form = {"client_id": CLIENT, "grant_type": "refresh_token", "refresh_token": refresh}
    with client_from(PEER, limit_oauth_token_per_ip=1) as busy:
        assert token_call(busy).status_code == 400  # uses up this address's one call
        refused = busy.post("/oauth/token", data=form)
    with client_from(OTHER_PEER) as calm:
        again = calm.post("/oauth/token", data=form)
        later = {**form, "refresh_token": again.json()["refresh_token"]}
        next_time = calm.post("/oauth/token", data=later)
    assert (refused.status_code, refused.json()["error"]) == (429, "slow_down")
    assert refused.headers["retry-after"].isdigit()
    assert again.status_code == 200
    assert next_time.status_code == 200  # the sign-in was not ended as a reuse


def capture(client: TestClient) -> httpx.Response:
    marker = new_marker()
    body = {"url": f"https://careers.example.com/{marker}", "posting": posting(marker)}
    return client.post(CAPTURE, json=body)


def test_co_src_06_capture_is_limited_per_person(world: World) -> None:
    with signed_in_client(EMAIL, limit_job_capture_per_user=2) as ravi:
        assert [capture(ravi).status_code for _ in range(2)] == [201, 201]
        assert_rate_limited(capture(ravi), DAY)
    with signed_in_client("meera@example.com", limit_job_capture_per_user=2) as meera:
        assert capture(meera).status_code == 201


def test_bm7_counters_hold_no_plain_address_or_email(world: World, admin_db: str) -> None:
    with client_from("203.0.113.77") as client:
        start(client)
        client.post("/auth/email/verify", json={"token": "made-up-link-token-000000"})
        token_call(client)
    with psycopg.connect(admin_db) as conn:
        columns = conn.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name = 'rate_counters' ORDER BY ordinal_position"
        ).fetchall()
        rows = conn.execute("SELECT key, row_to_json(r)::text FROM rate_counters r").fetchall()
    assert [c[0] for c in columns] == ["key", "window_start", "ends_at", "hits"]
    assert len(rows) == 3  # sign-in start, verify and token, each per IP
    for key, text in rows:
        assert len(key) == 32
        for plain in (b"203.0.113.77", EMAIL.encode(), CLIENT.encode()):
            assert plain not in key
            assert plain.decode() not in text
        assert re.search(r"203\.0\.113|ravi", text) is None


def test_bm7_app_role_cannot_read_or_change_counters(admin_db: str) -> None:
    with psycopg.connect(as_role("careeros_app")) as conn:
        for statement in ("SELECT * FROM rate_counters", "DELETE FROM rate_counters"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()


@pytest.mark.anyio
async def test_bm7_parallel_calls_never_pass_the_limit(admin_db: str) -> None:
    key = limits.key_for(b"test-only-secret", "parallel", "198.51.100.7")
    answers: list[int | None] = []
    pool = make_pool(as_role("careeros_app"), max_size=10)
    await pool.open()
    try:

        async def one() -> None:
            answers.append(await limits.take(pool, key, 5, DAY))

        async with anyio.create_task_group() as group:
            for _ in range(20):
                group.start_soon(one)
    finally:
        await pool.close()
    assert answers.count(None) == 5
    assert all(wait is not None and 1 <= wait <= DAY for wait in answers if wait is not None)
    with psycopg.connect(admin_db) as conn:
        hits = conn.execute("SELECT hits FROM rate_counters WHERE key = %s", (key,)).fetchone()
    assert hits == (5,)


@pytest.mark.anyio
async def test_bm7_ended_windows_are_cleaned_on_a_later_call(admin_db: str, app_pool: Any) -> None:
    old = limits.key_for(b"test-only-secret", "old", "198.51.100.7")
    assert await limits.take(app_pool, old, 5, DAY) is None
    next_window(admin_db)
    fresh = limits.key_for(b"test-only-secret", "fresh", "198.51.100.7")
    assert await limits.take(app_pool, fresh, 5, DAY) is None
    with psycopg.connect(admin_db) as conn:
        left = conn.execute("SELECT count(*) FROM rate_counters WHERE key = %s", (old,)).fetchone()
    assert left == (0,)


READ = "/api/v1/profiles"


def read(client: TestClient, **headers: str) -> httpx.Response:
    return client.get(READ, headers=headers)


def write(client: TestClient, **headers: str) -> httpx.Response:
    """A change to a profile nobody has: counted, then 404, so nothing is stored."""
    return client.patch(f"/api/v1/profiles/{uuid7()}", json={"name": "Data roles"}, headers=headers)


def test_bm7_reads_per_person_answer_429_with_retry_after(world: World) -> None:
    with signed_in_client(EMAIL, limit_reads_per_user=3) as ravi:
        assert [read(ravi).status_code for _ in range(3)] == [200, 200, 200]
        assert_rate_limited(read(ravi), DAY)


def test_bm7_writes_are_counted_apart_from_reads(world: World) -> None:
    with signed_in_client(EMAIL, limit_reads_per_user=1, limit_writes_per_user=2) as ravi:
        assert read(ravi).status_code == 200
        assert read(ravi).status_code == 429
        assert [write(ravi).status_code for _ in range(2)] == [404, 404]
        assert_rate_limited(write(ravi), DAY)


def test_bm7_two_people_are_counted_apart(world: World) -> None:
    with signed_in_client(EMAIL, limit_reads_per_user=1) as ravi:
        assert read(ravi).status_code == 200
        assert read(ravi).status_code == 429
    with signed_in_client("meera@example.com", limit_reads_per_user=1) as meera:
        assert read(meera).status_code == 200


def test_bm7_extension_token_counts_against_the_same_person(world: World) -> None:
    with signed_in_client(EMAIL, extension_redirects=REDIRECT, limit_reads_per_user=2) as ravi:
        access = exchange(ravi, code_for(ravi, scope="fill:read")).json()["access_token"]
        assert read(ravi).status_code == 200
        as_extension(ravi)
        bearer = {"Authorization": f"Bearer {access}"}
        first = ravi.get("/api/v1/profiles/default/fill-snapshot", headers=bearer)
        assert first.status_code != 429, first.text
        assert_rate_limited(ravi.get("/api/v1/profiles/default/fill-snapshot", headers=bearer), DAY)


def test_bm7_strangers_never_use_up_a_persons_count(world: World) -> None:
    with client_from() as stranger:
        assert [read(stranger).status_code for _ in range(3)] == [401] * 3
        made_up = read(stranger, Authorization="Bearer made-up-token")
        assert made_up.status_code == 401
    with signed_in_client(EMAIL, limit_reads_per_user=1, limit_writes_per_user=1) as ravi:
        # A forged change rides on Ravi's cookie but has no CSRF token: refused, not counted.
        assert [write(ravi, **{"X-CSRF-Token": "forged"}).status_code for _ in range(3)] == [
            403
        ] * 3
        assert write(ravi).status_code == 404
        assert read(ravi).status_code == 200


def test_bm7_not_accepted_yet_is_403_and_not_counted(world: World) -> None:
    email = f"newcomer-{uuid7().hex[-10:]}@example.com"
    with signed_in_client(email, accept=False, limit_reads_per_user=1) as newcomer:
        for _ in range(3):
            refused = read(newcomer)
            assert refused.status_code == 403
            assert refused.json()["error"]["code"] == "acceptance_required"
        current = {"is_18_or_older": True, "terms_version": "draft-2026-12"}
        current["privacy_version"] = "draft-2026-12"
        assert newcomer.post("/api/v1/me/acceptance", json=current).status_code == 204
        assert read(newcomer).status_code == 200
        assert read(newcomer).status_code == 429


def test_bm7_every_signed_in_route_is_counted(world: World) -> None:
    """Walks the published contract, so a new route is covered the day it is added."""
    with signed_in_client(EMAIL, limit_reads_per_user=1, limit_writes_per_user=1) as ravi:
        assert read(ravi).status_code == 200
        assert write(ravi).status_code == 404
        app = cast(FastAPI, ravi.app)
        for path, methods in app.openapi()["paths"].items():
            for method, operation in methods.items():
                if operation["operationId"] in PUBLIC | EXEMPT:
                    continue
                concrete = path.replace("{", "").replace("}", "")
                answer = ravi.request(method.upper(), concrete)
                assert answer.status_code == 429, (method, path, answer.text)

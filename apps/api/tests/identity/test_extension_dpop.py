"""The extension's tokens are bound to a key it made (DPoP, RFC 9449).

The extension keeps an ES256 private key and signs a small proof for every token request and API
call. The grant remembers the key's thumbprint, so a copied refresh or access token is useless
without the key. Proofs here are real ES256 signatures made with `cryptography`.
"""

import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import psycopg
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import dpop
from tests.conftest import World, as_role
from tests.identity.test_extension_sign_in import (
    CLIENT,
    REDIRECT,
    VERIFIER,
    as_extension,
    code_for,
    first_job,
    ravi,
    save_job,
    sha,
    token,
)
from tests.jobs.test_capture import CAPTURE
from tests.support.client import signed_in_client
from tests.support.jobs import seed

API = "http://localhost:8000"
TOKEN_URL = f"{API}/oauth/token"
APPLICATIONS_URL = f"{API}/api/v1/applications"
NO_JOB = "00000000-0000-7000-8000-000000000000"
DPOP, BEARER = "DPoP", "Bearer"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def part(value: dict[str, Any]) -> str:
    return b64(json.dumps(value).encode())


class Key:
    """An extension's ES256 key pair."""

    def __init__(self) -> None:
        self.private = ec.generate_private_key(ec.SECP256R1())

    def jwk(self) -> dict[str, str]:
        numbers = self.private.public_key().public_numbers()
        x, y = numbers.x.to_bytes(32, "big"), numbers.y.to_bytes(32, "big")
        return {"kty": "EC", "crv": "P-256", "x": b64(x), "y": b64(y)}

    def sign(self, data: bytes) -> str:
        r, s = decode_dss_signature(self.private.sign(data, ec.ECDSA(hashes.SHA256())))
        return b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))

    def proof(
        self,
        htm: str,
        htu: str,
        *,
        access: str | None = None,
        header: dict[str, Any] | None = None,
        claims: dict[str, Any] | None = None,
        signer: Key | None = None,
    ) -> str:
        head = {"typ": "dpop+jwt", "alg": "ES256", "jwk": self.jwk(), **(header or {})}
        body: dict[str, Any] = {"jti": str(uuid.uuid4()), "htm": htm, "htu": htu}
        body["iat"] = int(time.time())
        if access is not None:
            body["ath"] = b64(hashlib.sha256(access.encode()).digest())
        body.update(claims or {})
        signing_input = f"{part(head)}.{part(body)}"
        return f"{signing_input}.{(signer or self).sign(signing_input.encode())}"


def exchange_with(client: TestClient, code: str, proof: str | None) -> httpx.Response:
    form = {
        "client_id": CLIENT,
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": VERIFIER,
        "redirect_uri": REDIRECT,
    }
    return client.post("/oauth/token", data=form, headers={"DPoP": proof} if proof else {})


def refresh_with(client: TestClient, refresh: str, proof: str | None) -> httpx.Response:
    form = {"client_id": CLIENT, "grant_type": "refresh_token", "refresh_token": refresh}
    return client.post("/oauth/token", data=form, headers={"DPoP": proof} if proof else {})


def save_with(
    client: TestClient, access: str, job_id: str, proof: str | None, scheme: str = "DPoP"
) -> httpx.Response:
    headers = {"Authorization": f"{scheme} {access}"}
    if proof is not None:
        headers["DPoP"] = proof
    return client.post("/api/v1/applications", json={"job_id": job_id}, headers=headers)


def bound_sign_in(client: TestClient, key: Key) -> dict[str, str]:
    """Consent in the browser, then the extension swaps the code with a proof by `key`."""
    code = code_for(client)
    as_extension(client)
    answer = exchange_with(client, code, key.proof("POST", TOKEN_URL))
    assert answer.status_code == 200, answer.text
    tokens: dict[str, str] = answer.json()
    return tokens


def assert_dpop_refused(response: httpx.Response) -> None:
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] == "unauthenticated"
    challenge = response.headers["www-authenticate"]
    assert challenge == 'DPoP error="invalid_dpop_proof", algs="ES256"'


def test_co_ai_01_dpop_thumbprint_and_ath_match_the_rfc_examples() -> None:
    # The example key and access token of RFC 9449 section 4 / 7.1, with their published values.
    jwk = {
        "kty": "EC",
        "crv": "P-256",
        "x": "l8tFrhx-34tV3hRICRDY9zCkDlpBhF42UQUfWVAWBFs",
        "y": "9VE4jf_Ok_o64zbTTlcuNJajHmt6v9TDVrU0CdvGRDA",
    }
    assert dpop.thumbprint(jwk["x"], jwk["y"]) == "0ZcOCORZNYy-DWpqq30jZyJGHTN0d2HglBV3uiguA4I"
    access = "Kz~8mXK1EalYznwH-LC-1fBAo.4Ljp~zsPE_NeO.gxU"
    assert dpop.access_hash(access) == "fUHyO2r2Z3DZ53EsNrWBb0xWXoaNy59IiKCAqksmQEo"


def test_co_ai_01_dpop_htu_ignores_query_fragment_case_and_default_port() -> None:
    key = Key()
    for htu in (
        f"{TOKEN_URL}?a=1#b",
        "HTTP://LocalHost:8000/oauth/token",
        "https://api.example.com:443/oauth/token",
    ):
        target = TOKEN_URL if "8000" in htu else "https://api.example.com/oauth/token"
        assert dpop.check(key.proof("POST", htu), "POST", target).jkt == dpop.thumbprint(
            key.jwk()["x"], key.jwk()["y"]
        )
    with pytest.raises(dpop.ProofError):
        dpop.check(key.proof("POST", f"{API}/oauth/token/"), "POST", TOKEN_URL)


@pytest.mark.anyio
async def test_co_ai_01_dpop_bound_sign_in_saves_a_job_and_refreshes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    key = Key()
    with ravi() as client:
        job_id = first_job(client, marker)
        tokens = bound_sign_in(client, key)
        assert tokens["token_type"] == DPOP
        access = tokens["access_token"]

        proof = key.proof("POST", APPLICATIONS_URL, access=access)
        saved = save_with(client, access, job_id, proof)
        assert saved.status_code == 201, saved.text

        rotated = refresh_with(client, tokens["refresh_token"], key.proof("POST", TOKEN_URL))
        assert rotated.status_code == 200, rotated.text
        assert rotated.json()["token_type"] == DPOP
        fresh = rotated.json()["access_token"]
        again = save_with(client, fresh, job_id, key.proof("POST", APPLICATIONS_URL, access=fresh))
        assert again.status_code == 200, again.text


def test_co_ai_01_dpop_metadata_names_es256(world: World) -> None:
    with ravi() as client:
        meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["dpop_signing_alg_values_supported"] == ["ES256"]


def hs256(key: Key) -> str:
    head = part({"typ": "dpop+jwt", "alg": "HS256", "jwk": key.jwk()})
    body = part({"jti": "j-hs", "htm": "POST", "htu": TOKEN_URL, "iat": int(time.time())})
    mac = hmac.new(key.jwk()["x"].encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(mac)}"


def with_private_part(key: Key) -> str:
    d = b64(key.private.private_numbers().private_value.to_bytes(32, "big"))
    return key.proof("POST", TOKEN_URL, header={"jwk": {**key.jwk(), "d": d}})


BAD_PROOFS: dict[str, Callable[[Key, Key], str]] = {
    "wrong_htm": lambda k, _: k.proof("GET", TOKEN_URL),
    "wrong_htu_path": lambda k, _: k.proof("POST", f"{API}/oauth/revoke"),
    "wrong_htu_host": lambda k, _: k.proof("POST", "https://evil.example/oauth/token"),
    "stale_iat": lambda k, _: k.proof("POST", TOKEN_URL, claims={"iat": int(time.time()) - 900}),
    "future_iat": lambda k, _: k.proof("POST", TOKEN_URL, claims={"iat": int(time.time()) + 900}),
    "iat_not_a_number": lambda k, _: k.proof("POST", TOKEN_URL, claims={"iat": "now"}),
    "iat_huge": lambda k, _: k.proof("POST", TOKEN_URL, claims={"iat": 10**400}),
    "no_jti": lambda k, _: k.proof("POST", TOKEN_URL, claims={"jti": None}),
    "alg_none": lambda k, _: (
        k.proof("POST", TOKEN_URL, header={"alg": "none"}).rsplit(".", 1)[0] + "."
    ),
    "alg_hs256": lambda k, _: hs256(k),
    "jwk_with_private_d": lambda k, _: with_private_part(k),
    "wrong_typ": lambda k, _: k.proof("POST", TOKEN_URL, header={"typ": "JWT"}),
    "signed_by_another_key": lambda k, other: k.proof("POST", TOKEN_URL, signer=other),
    "not_a_jwt": lambda _k, _o: "not-a-jwt",
}


@pytest.mark.parametrize("case", list(BAD_PROOFS))
def test_co_ai_01_dpop_bad_refresh_proof_is_refused_and_ends_nothing(
    world: World, case: str
) -> None:
    key, other = Key(), Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        refused = refresh_with(client, tokens["refresh_token"], BAD_PROOFS[case](key, other))
        assert refused.status_code == 400, refused.text
        assert refused.json()["error"] == "invalid_dpop_proof"
        assert refused.headers["cache-control"] == "no-store"
        # The refresh token was not spent and the sign-in was not ended.
        good = refresh_with(client, tokens["refresh_token"], key.proof("POST", TOKEN_URL))
        assert good.status_code == 200, good.text


def test_co_ai_01_dpop_refresh_without_the_key_never_signs_the_owner_out(world: World) -> None:
    key, thief = Key(), Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        rotated = refresh_with(client, tokens["refresh_token"], key.proof("POST", TOKEN_URL))
        assert rotated.status_code == 200
        # A thief holds the old (already used) and the current refresh token, but not the key.
        for stolen in (tokens["refresh_token"], rotated.json()["refresh_token"]):
            for proof in (None, thief.proof("POST", TOKEN_URL)):
                refused = refresh_with(client, stolen, proof)
                assert refused.status_code == 400
                assert refused.json()["error"] == "invalid_grant"
        current = rotated.json()
        still = refresh_with(client, current["refresh_token"], key.proof("POST", TOKEN_URL))
        assert still.status_code == 200, still.text


def test_co_ai_01_dpop_a_replayed_proof_is_refused(world: World) -> None:
    key = Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        proof = key.proof("POST", TOKEN_URL)
        first = refresh_with(client, tokens["refresh_token"], proof)
        assert first.status_code == 200
        replayed = refresh_with(client, first.json()["refresh_token"], proof)
        assert replayed.json()["error"] == "invalid_dpop_proof"
        fresh = refresh_with(client, first.json()["refresh_token"], key.proof("POST", TOKEN_URL))
        assert fresh.status_code == 200, fresh.text


def stored_jti(admin_db: str, key: Key, jti: str) -> bool:
    jwk = key.jwk()
    jti_hash = sha(f"{dpop.thumbprint(jwk['x'], jwk['y'])}\n{jti}")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT 1 FROM dpop_jtis WHERE jti_hash = %s", (jti_hash,)).fetchone()
    return row is not None


def test_co_ai_01_dpop_a_made_up_code_or_token_never_fills_the_replay_store(
    world: World, admin_db: str
) -> None:
    key = Key()
    jtis = [f"stranger-{uuid.uuid4()}" for _ in range(2)]
    with ravi() as client:
        as_extension(client)
        code_proof = key.proof("POST", TOKEN_URL, claims={"jti": jtis[0]})
        refresh_proof = key.proof("POST", TOKEN_URL, claims={"jti": jtis[1]})
        made_up = [exchange_with(client, "c" * 43, code_proof)]
        made_up.append(refresh_with(client, "r" * 43, refresh_proof))
    assert [r.json()["error"] for r in made_up] == ["invalid_grant"] * 2
    assert not any(stored_jti(admin_db, key, jti) for jti in jtis)


def test_co_ai_01_dpop_a_real_refresh_keeps_its_proof_and_a_replay_ends_nothing(
    world: World, admin_db: str
) -> None:
    key = Key()
    jti = f"ravi-refresh-{uuid.uuid4()}"
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        proof = key.proof("POST", TOKEN_URL, claims={"jti": jti})
        first = refresh_with(client, tokens["refresh_token"], proof)
        assert first.status_code == 200, first.text
        assert stored_jti(admin_db, key, jti)
        # The same request again (old token, same proof) is a replay: refused, the sign-in kept.
        again = refresh_with(client, tokens["refresh_token"], proof)
        assert again.json()["error"] == "invalid_dpop_proof"
        still = refresh_with(client, first.json()["refresh_token"], key.proof("POST", TOKEN_URL))
        assert still.status_code == 200, still.text


def test_co_ai_01_dpop_api_call_htu_is_the_path_as_sent(world: World) -> None:
    key = Key()
    with ravi() as client:
        access = bound_sign_in(client, key)["access_token"]
        url = "/api/v1/profiles/defaul%74/fill-snapshot"  # %74 is "t"; the extension signs it so
        headers = {"Authorization": f"DPoP {access}"}
        signed_as_sent = key.proof("GET", f"{API}{url}", access=access)
        sent = client.get(url, headers={**headers, "DPoP": signed_as_sent})
        decoded = key.proof("GET", f"{API}/api/v1/profiles/default/fill-snapshot", access=access)
        other = client.get(url, headers={**headers, "DPoP": decoded})
    assert sent.status_code == 200, sent.text
    assert_dpop_refused(other)


def test_co_ai_01_dpop_two_proof_headers_are_refused(world: World) -> None:
    key = Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        form = {"client_id": CLIENT, "grant_type": "refresh_token"}
        form["refresh_token"] = tokens["refresh_token"]
        two = [("DPoP", key.proof("POST", TOKEN_URL)), ("DPoP", key.proof("POST", TOKEN_URL))]
        refused = client.post("/oauth/token", data=form, headers=two)
    assert refused.json()["error"] == "invalid_dpop_proof"


def test_co_ai_01_dpop_api_call_needs_a_matching_proof(world: World) -> None:
    key, other = Key(), Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        access = tokens["access_token"]
        another_token = "a" * 43
        refused = {
            "no_proof": save_with(client, access, NO_JOB, None),
            "no_ath": save_with(client, access, NO_JOB, key.proof("POST", APPLICATIONS_URL)),
            "wrong_ath": save_with(
                client, access, NO_JOB, key.proof("POST", APPLICATIONS_URL, access=another_token)
            ),
            "other_key": save_with(
                client, access, NO_JOB, other.proof("POST", APPLICATIONS_URL, access=access)
            ),
            "wrong_htu": save_with(
                client, access, NO_JOB, key.proof("POST", f"{API}/api/v1/jobs", access=access)
            ),
            "wrong_htm": save_with(
                client, access, NO_JOB, key.proof("GET", APPLICATIONS_URL, access=access)
            ),
        }
        for case, response in refused.items():
            assert response.status_code == 401, case
            assert_dpop_refused(response)
        # The proof is checked before the job is looked up: a good one reaches the 404.
        good = key.proof("POST", APPLICATIONS_URL, access=access)
        assert save_with(client, access, NO_JOB, good).status_code == 404
        assert_dpop_refused(save_with(client, access, NO_JOB, good))  # used once already


def test_co_ai_01_dpop_bound_token_as_bearer_is_401(world: World) -> None:
    key = Key()
    with ravi() as client:
        access = bound_sign_in(client, key)["access_token"]
        proof = key.proof("POST", APPLICATIONS_URL, access=access)
        as_bearer = save_with(client, access, NO_JOB, proof, scheme="Bearer")
        plain = save_job(client, access, NO_JOB)
    for response in (as_bearer, plain):
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == 'Bearer error="invalid_token"'


def test_co_ai_01_dpop_unbound_token_with_dpop_scheme_is_401(world: World) -> None:
    key = Key()
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        access = token(
            client,
            grant_type="authorization_code",
            code=code,
            code_verifier=VERIFIER,
            redirect_uri=REDIRECT,
        ).json()["access_token"]
        response = save_with(
            client, access, NO_JOB, key.proof("POST", APPLICATIONS_URL, access=access)
        )
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'DPoP error="invalid_token", algs="ES256"'


def test_co_ai_01_dpop_insufficient_scope_names_the_dpop_scheme(world: World) -> None:
    key = Key()
    with ravi() as client:
        code = code_for(client, scope="fill:read")
        as_extension(client)
        access = exchange_with(client, code, key.proof("POST", TOKEN_URL)).json()["access_token"]
        response = save_with(
            client, access, NO_JOB, key.proof("POST", APPLICATIONS_URL, access=access)
        )
    assert response.status_code == 403
    assert response.headers["www-authenticate"] == (
        'DPoP error="insufficient_scope", scope="jobs:save"'
    )


def test_co_ai_01_dpop_bound_token_works_on_a_get_route(world: World) -> None:
    key = Key()
    with ravi() as client:
        access = bound_sign_in(client, key)["access_token"]
        url = "/api/v1/profiles/default/fill-snapshot"
        proof = key.proof("GET", f"{API}{url}", access=access)
        response = client.get(url, headers={"Authorization": f"DPoP {access}", "DPoP": proof})
    assert response.status_code == 200, response.text


def test_co_ai_01_dpop_capture_takes_a_bound_token(world: World) -> None:
    key = Key()
    with ravi() as client:
        access = bound_sign_in(client, key)["access_token"]
        proof = key.proof("POST", f"{API}{CAPTURE}", access=access)
        body = {"url": "https://careers.example.com/dpop-capture", "text": "Data engineer, Austin"}
        response = client.post(
            CAPTURE, json=body, headers={"Authorization": f"DPoP {access}", "DPoP": proof}
        )
    assert response.status_code in (200, 201), response.text


def require_dpop_client() -> Any:
    return signed_in_client(
        "ravi@example.com", extension_redirects=REDIRECT, oauth_require_dpop=True
    )


def test_co_ai_01_dpop_required_refuses_unbound_sign_ins(world: World) -> None:
    with ravi() as old_app:
        code = code_for(old_app)
        as_extension(old_app)
        unbound = exchange_with(old_app, code, None).json()
        assert unbound["token_type"] == BEARER
        assert save_job(old_app, unbound["access_token"], NO_JOB).status_code == 404
    with require_dpop_client() as client:
        code = code_for(client)
        as_extension(client)
        no_proof = exchange_with(client, code, None)
        assert (no_proof.status_code, no_proof.json()["error"]) == (400, "invalid_dpop_proof")
        bearer = save_job(client, unbound["access_token"], NO_JOB)
        assert bearer.status_code == 401
        assert bearer.headers["www-authenticate"] == 'DPoP algs="ES256"'
        refreshed = refresh_with(client, unbound["refresh_token"], None)
        assert refreshed.json()["error"] == "invalid_dpop_proof"
        key = Key()
        with_key = refresh_with(client, unbound["refresh_token"], key.proof("POST", TOKEN_URL))
        assert with_key.json()["error"] == "invalid_grant"
        # A sign-in with a proof works as usual.
        code = code_for_again(client)
        bound = exchange_with(client, code, key.proof("POST", TOKEN_URL))
        assert bound.json()["token_type"] == DPOP


def code_for_again(client: TestClient) -> str:
    """as_extension dropped the cookies; sign in to the web app again for one more consent."""
    with require_dpop_client() as browser:
        return code_for(browser)


def test_co_ai_01_dpop_replay_store_holds_no_plain_jti(world: World, admin_db: str) -> None:
    key = Key()
    jti = f"ravi-proof-{uuid.uuid4()}"
    with ravi() as client:
        code = code_for(client)
        as_extension(client)
        proof = key.proof("POST", TOKEN_URL, claims={"jti": jti})
        assert exchange_with(client, code, proof).status_code == 200
    with psycopg.connect(admin_db) as conn:
        columns = conn.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name = 'dpop_jtis' ORDER BY ordinal_position"
        ).fetchall()
        rows = conn.execute("SELECT jti_hash, row_to_json(r)::text FROM dpop_jtis r").fetchall()
    assert [c[0] for c in columns] == ["jti_hash", "expires_at"]
    assert rows
    for jti_hash, text in rows:
        assert len(jti_hash) == 32
        assert jti.encode() not in jti_hash
        assert jti not in text


def test_co_ai_01_dpop_app_role_cannot_read_or_change_the_replay_store(admin_db: str) -> None:
    with psycopg.connect(as_role("careeros_app")) as conn:
        for statement in ("SELECT * FROM dpop_jtis", "DELETE FROM dpop_jtis"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()


def test_co_ai_01_dpop_old_token_functions_never_serve_a_bound_grant(world: World) -> None:
    """The token check as it was before DPoP stays callable for older code; it must treat every
    call as "no proof" and so refuse a key-bound grant. The refresh as it was before DPoP may no
    longer be run by the app at all (it skips the grant lifetime too)."""
    key = Key()
    with ravi() as client:
        tokens = bound_sign_in(client, key)
        with psycopg.connect(as_role("careeros_app"), autocommit=True) as conn:
            resolved = conn.execute(
                "SELECT * FROM oauth_token_resolve(%s)", (sha(tokens["access_token"]),)
            ).fetchall()
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    "SELECT oauth_refresh(%s, %s, %s, %s, interval '15 minutes',"
                    " interval '7 days')",
                    (sha(tokens["refresh_token"]), CLIENT, sha("new-a"), sha("new-r")),
                )
        assert resolved == []
        still = refresh_with(client, tokens["refresh_token"], key.proof("POST", TOKEN_URL))
        assert still.status_code == 200, still.text

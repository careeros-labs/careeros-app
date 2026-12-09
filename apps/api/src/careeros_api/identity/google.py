"""Sign in with Google (OpenID Connect, authorization code + PKCE), as a client only.

The start step makes a random state, nonce and PKCE verifier and keeps them, with the page to go
back to, in a short-lived signed cookie in the person's own browser (HttpOnly, so page scripts never
see it). The callback checks the state against that cookie, swaps the code for an ID token at
Google, and checks the token's RS256 signature against Google's published keys and its claims.
Only the "openid email" scope is asked for.
"""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx2
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from careeros_api.settings import Settings

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (an address, not a secret)
CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
FLOW_SECONDS = 600
KEYS_SECONDS = 3600
# An unknown kid may mean Google rotated its keys; ask again, but not more than once a minute.
REFETCH_GAP = 60
MAX_NEXT = 2000
SIGN_IN = b"careeros google sign-in"


class GoogleError(Exception):
    """Why sign-in stopped, as the short code the sign-in page gets."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Flow:
    state: str
    nonce: str
    verifier: str
    next: str
    expires: int


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str


def callback_url(settings: Settings) -> str:
    return settings.public_url.rstrip("/") + "/auth/google/callback"


def safe_next(value: str | None) -> str:
    """A path on this site, or "/" (Today); never a way to send someone to another site."""
    if not value or len(value) > MAX_NEXT or not value.startswith("/") or value.startswith("//"):
        return "/"
    # Browsers read "\" as "/" and drop tabs and newlines, so "/\evil.com" means "//evil.com".
    if "\\" in value or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        return "/"
    parts = urlsplit(value)
    return "/" if parts.scheme or parts.netloc else value


def new_flow(next_path: str) -> Flow:
    return Flow(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        verifier=secrets.token_urlsafe(48),
        next=safe_next(next_path),
        expires=int(time.time()) + FLOW_SECONDS,
    )


def authorize_url(settings: Settings, flow: Flow) -> str:
    query = {
        "response_type": "code",
        "client_id": settings.google_client_id,
        "redirect_uri": callback_url(settings),
        "scope": "openid email",
        "state": flow.state,
        "nonce": flow.nonce,
        "code_challenge": challenge(flow.verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def challenge(verifier: str) -> str:
    """The PKCE S256 code challenge for a verifier."""
    return _b64(hashlib.sha256(verifier.encode()).digest())


def seal(secret: bytes, flow: Flow) -> str:
    return pack(secret, SIGN_IN, asdict(flow))


def unseal(secret: bytes, value: str | None) -> Flow | None:
    """The flow from the cookie, or None when it is missing, forged or older than 10 minutes."""
    try:
        flow = Flow(**unpack(secret, SIGN_IN, value))
    except ValueError, TypeError:
        return None
    return flow if flow.expires > time.time() else None


def pack(secret: bytes, purpose: bytes, data: dict[str, Any]) -> str:
    """Signed (not secret) cookie text. `purpose` keeps one flow's cookie from passing as
    another's."""
    body = _b64(json.dumps(data, separators=(",", ":")).encode())
    return f"{body}.{_sign(secret, purpose, body)}"


def unpack(secret: bytes, purpose: bytes, value: str | None) -> dict[str, Any]:
    """The data from `pack`; ValueError when it is missing or forged."""
    body, _, signature = (value or "").partition(".")
    if not body or not hmac.compare_digest(signature, _sign(secret, purpose, body)):
        raise ValueError("missing or forged")
    data = json.loads(_unb64(body))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


class KeyCache:
    """Google's signing keys by kid, kept for an hour."""

    def __init__(self) -> None:
        self.keys: dict[str, rsa.RSAPublicKey] = {}
        self.fetched = 0.0

    async def get(self, http: httpx2.AsyncClient, kid: str) -> rsa.RSAPublicKey:
        age = time.monotonic() - self.fetched
        if age > KEYS_SECONDS or (kid not in self.keys and age > REFETCH_GAP):
            self.keys = await _fetch_keys(http)
            self.fetched = time.monotonic()
        if kid not in self.keys:
            raise GoogleError("bad_token")
        return self.keys[kid]


async def sign_in_identity(
    settings: Settings, http: httpx2.AsyncClient, keys: KeyCache, flow: Flow, code: str
) -> Identity:
    """Swaps the code for an ID token and returns who Google says signed in."""
    answer = await swap_code(settings, http, code, flow.verifier, callback_url(settings))
    return await identity_in(settings, http, keys, answer, flow.nonce)


async def swap_code(
    settings: Settings, http: httpx2.AsyncClient, code: str, verifier: str, redirect_uri: str
) -> dict[str, Any]:
    """Google's token answer (JSON object) for an authorization code and its PKCE verifier."""
    secret = settings.google_client_secret
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": settings.google_client_id or "",
        "client_secret": secret.get_secret_value() if secret else "",
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    try:
        answer = await http.post(TOKEN_URL, data=form)
    except httpx2.HTTPError as exc:
        raise GoogleError("google_unavailable") from exc
    if answer.status_code != 200:
        raise GoogleError("bad_token")
    try:
        body = answer.json()
    except ValueError as exc:
        raise GoogleError("bad_token") from exc
    if not isinstance(body, dict):
        raise GoogleError("bad_token")
    return body


async def identity_in(
    settings: Settings,
    http: httpx2.AsyncClient,
    keys: KeyCache,
    answer: dict[str, Any],
    nonce: str,
) -> Identity:
    """Who the ID token in a token answer names, after every check."""
    id_token = answer.get("id_token")
    if not isinstance(id_token, str):
        raise GoogleError("bad_token")
    claims = await verify_id_token(http, keys, id_token, settings.google_client_id or "")
    return _identity(claims, nonce)


async def verify_id_token(
    http: httpx2.AsyncClient, keys: KeyCache, token: str, client_id: str
) -> dict[str, Any]:
    """Checks the RS256 signature against Google's keys, the issuer, audience and expiry."""
    if token.count(".") != 2:
        raise GoogleError("bad_token")
    head, body, signature = token.split(".")
    header, claims = _json_object(head), _json_object(body)
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or "crit" in header:
        raise GoogleError("bad_token")
    key = await keys.get(http, kid)
    try:
        key.verify(
            _unb64(signature), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256()
        )
    except (InvalidSignature, ValueError) as exc:
        raise GoogleError("bad_token") from exc
    exp = claims.get("exp")
    if (
        claims.get("iss") not in ISSUERS
        or claims.get("aud") != client_id
        or type(exp) is not int
        or exp <= time.time()
    ):
        raise GoogleError("bad_token")
    return claims


def _identity(claims: dict[str, Any], nonce: str) -> Identity:
    sent_nonce, subject, email = claims.get("nonce"), claims.get("sub"), claims.get("email")
    if not isinstance(sent_nonce, str) or not hmac.compare_digest(sent_nonce, nonce):
        raise GoogleError("bad_token")
    # Only an address Google checked may link to an account; JSON true, never the text "true".
    if claims.get("email_verified") is not True:
        raise GoogleError("bad_token")
    if (
        not isinstance(subject, str)
        or not subject
        or not isinstance(email, str)
        or "@" not in email
    ):
        raise GoogleError("bad_token")
    return Identity(subject, email.strip().lower())


async def _fetch_keys(http: httpx2.AsyncClient) -> dict[str, rsa.RSAPublicKey]:
    try:
        answer = await http.get(CERTS_URL)
        found = answer.json()["keys"] if answer.status_code == 200 else None
    except (httpx2.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise GoogleError("google_unavailable") from exc
    if not isinstance(found, list):
        raise GoogleError("google_unavailable")
    keys = {}
    for jwk in found:
        if isinstance(jwk, dict) and jwk.get("kty") == "RSA" and isinstance(jwk.get("kid"), str):
            try:
                n, e = (int.from_bytes(_unb64(str(jwk[k])), "big") for k in ("n", "e"))
                keys[jwk["kid"]] = rsa.RSAPublicNumbers(e, n).public_key()
            except KeyError, ValueError:
                continue
    return keys


def _json_object(part: str) -> dict[str, Any]:
    try:
        value = json.loads(_unb64(part))
    except ValueError as exc:  # also bad base64 and bad UTF-8
        raise GoogleError("bad_token") from exc
    if not isinstance(value, dict):
        raise GoogleError("bad_token")
    return value


def _sign(secret: bytes, purpose: bytes, body: str) -> str:
    # A key of its own, so this signature can never stand in for a CSRF token made with `secret`.
    own = hmac.new(secret, purpose, hashlib.sha256).digest()
    return _b64(hmac.new(own, body.encode(), hashlib.sha256).digest())


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except binascii.Error as exc:
        raise ValueError("not base64url") from exc

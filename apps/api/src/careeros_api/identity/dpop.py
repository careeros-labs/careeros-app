"""DPoP (RFC 9449): a proof that a request comes from whoever holds one private key.

The extension makes an ES256 (P-256) key pair and keeps the private key. With every token request
and API call it sends a DPoP header: a small JWT signed by that key, naming the method and address
it is for, the time, a random id (jti) and, on API calls, a hash of the access token (ath). The
grant remembers the key's thumbprint (jkt), so a copied refresh or access token is useless without
the key. Only ES256 is accepted; no server nonces (use_dpop_nonce) yet.
"""

import base64
import binascii
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

ALGS = ["ES256"]
# A proof's iat may be this many seconds off our clock, either way (the user's clock may drift).
WINDOW = 300
# A proof is accepted until iat + WINDOW, and iat may be WINDOW ahead: keep its jti that long.
REPLAY_TTL = timedelta(seconds=2 * WINDOW)
# Ours are about 700 characters; anything much longer is not a proof we sent.
MAX_PROOF = 2048
MAX_JTI = 200
_B64URL = re.compile(r"[A-Za-z0-9_-]*")
_DEFAULT_PORTS = {"http": 80, "https": 443}


class ProofError(Exception):
    """Why a proof was refused, in a sentence for the extension's developer."""


@dataclass(frozen=True)
class Proof:
    jkt: str  # RFC 7638 thumbprint of the proof's public key
    jti_hash: bytes  # what the replay store keeps; never the jti itself


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def thumbprint(x: str, y: str) -> str:
    """RFC 7638: SHA-256 of the required members in key order, no spaces."""
    members = json.dumps({"crv": "P-256", "kty": "EC", "x": x, "y": y}, separators=(",", ":"))
    return b64url(hashlib.sha256(members.encode()).digest())


def access_hash(access_token: str) -> str:
    """The ath claim: base64url SHA-256 of the access token."""
    return b64url(hashlib.sha256(access_token.encode()).digest())


def check(proof: str, method: str, url: str, access_token: str | None = None) -> Proof:
    """Checks one proof for this request; `access_token` when the request presents one.

    Does not check replay: the caller records jti_hash, after it knows the key is the right one.
    """
    if len(proof) > MAX_PROOF or proof.count(".") != 2:
        raise ProofError("The DPoP header is not a signed JWT.")
    head_part, body_part, sig_part = proof.split(".")
    header, claims = _object(head_part), _object(body_part)
    if header.get("typ") != "dpop+jwt":
        raise ProofError("The proof's typ must be dpop+jwt.")
    if header.get("alg") not in ALGS:
        raise ProofError("Sign the proof with ES256.")
    if "crit" in header:
        raise ProofError("The proof has header parameters we do not support.")
    x, y, key = _public_key(header.get("jwk"))
    signature = _decode(sig_part)
    if len(signature) != 64:
        raise ProofError("The proof's signature is not an ES256 signature.")
    der = encode_dss_signature(
        int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")
    )
    try:
        key.verify(der, f"{head_part}.{body_part}".encode(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as exc:
        raise ProofError("The proof's signature does not match its key.") from exc
    jti = _check_claims(claims, method, url, access_token)
    jkt = thumbprint(b64url(x), b64url(y))
    return Proof(jkt, hashlib.sha256(f"{jkt}\n{jti}".encode()).digest())


def _check_claims(claims: dict[str, Any], method: str, url: str, access_token: str | None) -> str:
    """Returns the jti."""
    jti = claims.get("jti")
    if not isinstance(jti, str) or not 0 < len(jti) <= MAX_JTI:
        raise ProofError("The proof needs a jti.")
    if claims.get("htm") != method:
        raise ProofError("The proof's htm is not this request's method.")
    htu = claims.get("htu")
    if not isinstance(htu, str) or _target(htu) != _target(url):
        raise ProofError("The proof's htu is not this request's address.")
    iat = claims.get("iat")
    # bool is an int in Python; whole numbers keep out NaN and infinity, and integer maths keeps
    # a huge iat from overflowing a float.
    if type(iat) is not int or abs(int(time.time()) - iat) > WINDOW:
        raise ProofError("The proof's iat is missing or too far from the server's time.")
    if access_token is not None:
        ath = claims.get("ath")
        expected = access_hash(access_token).encode()
        if not isinstance(ath, str) or not hmac.compare_digest(ath.encode(), expected):
            raise ProofError("The proof's ath does not match the access token.")
    return jti


def _public_key(jwk: Any) -> tuple[bytes, bytes, ec.EllipticCurvePublicKey]:
    if not isinstance(jwk, dict):
        raise ProofError("The proof needs its public key as jwk.")
    if "d" in jwk:
        raise ProofError("The proof's jwk must not hold the private key.")
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ProofError("The proof's key must be an EC P-256 key.")
    coords = jwk.get("x"), jwk.get("y")
    if not all(isinstance(c, str) for c in coords):
        raise ProofError("The proof's jwk needs x and y.")
    x, y = (_decode(str(c)) for c in coords)
    if len(x) != 32 or len(y) != 32:
        raise ProofError("The proof's key is not a P-256 point.")
    numbers = ec.EllipticCurvePublicNumbers(
        int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()
    )
    try:
        return x, y, numbers.public_key()
    except ValueError as exc:
        raise ProofError("The proof's key is not a P-256 point.") from exc


def _decode(text: str) -> bytes:
    if not _B64URL.fullmatch(text):
        raise ProofError("The proof is not base64url.")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except binascii.Error as exc:
        raise ProofError("The proof is not base64url.") from exc


def _object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(_decode(text))
    except ValueError as exc:  # also bad UTF-8 and bad JSON
        raise ProofError("The proof is not JSON.") from exc
    if not isinstance(value, dict):
        raise ProofError("The proof is not a JSON object.")
    return value


def _target(url: str) -> tuple[str, str | None, int | None, str] | None:
    """RFC 9449 section 4.3: compare without query and fragment, after RFC 3986 normalising of
    the scheme, host and default port."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    return scheme, parts.hostname, _DEFAULT_PORTS.get(scheme) if port is None else port, parts.path

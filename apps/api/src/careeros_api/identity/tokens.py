"""Random secrets and their hashes. Only the hash is stored; the value goes in a cookie or link."""

import hashlib
import hmac
import secrets


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def csrf_token(key: bytes, session_hash: bytes) -> str:
    """Signed double-submit token: random + "." + HMAC(key, session hash + random)."""
    nonce = secrets.token_urlsafe(16)
    return f"{nonce}.{_sign(key, session_hash, nonce)}"


def csrf_valid(key: bytes, session_hash: bytes, token: str) -> bool:
    nonce, _, signature = token.partition(".")
    return bool(nonce) and hmac.compare_digest(signature, _sign(key, session_hash, nonce))


def _sign(key: bytes, session_hash: bytes, nonce: str) -> str:
    return hmac.new(key, session_hash + nonce.encode(), hashlib.sha256).hexdigest()

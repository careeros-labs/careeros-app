"""OAuth 2.1 for our own browser extension.

One public client, `careeros-extension`: authorization code with PKCE S256 only, access tokens of
15 minutes, refresh tokens of 7 days that rotate on every use. Only SHA-256 hashes are stored.
A code swapped with a DPoP proof makes a grant bound to that proof's key (identity/dpop.py): its
refresh and access tokens then work only with a fresh proof by the same key.
"""

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, get_args
from urllib.parse import urlencode, urlsplit

from psycopg import AsyncConnection, Rollback
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import dpop, repo
from careeros_api.identity.service import Principal
from careeros_api.identity.tokens import digest, new_secret
from careeros_api.platform import legal_log
from careeros_api.platform.db import scoped_tx

CLIENT_ID = "careeros-extension"
# Plain words for the consent page, one per scope the extension may ask for.
SCOPES = {
    "jobs:save": "Save job pages you are looking at to your CareerOS tracker.",
    "fill:read": "Read your profile and answers to fill application forms. You still click Submit.",
    "runs:needs_you": "See applications that need you, so you can finish them in this browser.",
}
# Read scopes a person can give an AI assistant's MCP token in Settings.
MCP_CLIENT_ID = "careeros-mcp"
McpScope = Literal["jobs:read", "applications:read", "interviews:read", "today:read"]
MCP_SCOPES = frozenset(get_args(McpScope))
# Lets the assistant ask for a change that waits for the person's OK; never a change itself.
MCP_PROPOSE = "actions:propose"
CODE_TTL = timedelta(seconds=60)
ACCESS_TTL = timedelta(minutes=15)
REFRESH_TTL = timedelta(days=7)
_TTLS = (ACCESS_TTL, REFRESH_TTL)
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43,128}")
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")  # RFC 7636 section 4.1
MAX_STATE = 500
# Our codes and tokens are 43 characters; anything much longer is not ours.
MAX_TOKEN = 200


class OAuthError(Exception):
    """An RFC 6749 error code, plus a sentence for the extension's developer."""

    def __init__(self, error: str, description: str) -> None:
        super().__init__(error)
        self.error = error
        self.description = description


class ShowOnPageError(Exception):
    """A bad client or redirect address: tell the person, never redirect (RFC 6749 4.1.2.1)."""


@dataclass(frozen=True)
class AuthRequest:
    redirect_uri: str
    state: str
    code_challenge: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class Tokens:
    access: str
    refresh: str
    scopes: tuple[str, ...]
    jkt: str | None  # the DPoP key the grant is bound to; None = Bearer


def single(pairs: list[tuple[str, str]]) -> dict[str, str]:
    """Parameters must not repeat (RFC 6749 section 3.1)."""
    params = dict(pairs)
    if len(params) != len(pairs):
        raise OAuthError("invalid_request", "A parameter was sent more than once.")
    return params


def check_client(params: dict[str, str], redirects: frozenset[str]) -> str:
    """Returns the redirect address answers may go to (exact match with the setting)."""
    if params.get("client_id") != CLIENT_ID:
        raise ShowOnPageError("This app is not known to CareerOS.")
    redirect_uri = params.get("redirect_uri", "")
    if redirect_uri not in redirects:
        raise ShowOnPageError("This app asked to send you to an address CareerOS does not allow.")
    return redirect_uri


def check_request(params: dict[str, str], redirect_uri: str) -> AuthRequest:
    """Everything after the client; these errors go back to the checked redirect address."""
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
    challenge = params.get("code_challenge", "")
    if params.get("code_challenge_method") != "S256" or not _CHALLENGE.fullmatch(challenge):
        raise OAuthError("invalid_request", "PKCE with code_challenge_method=S256 is required.")
    state = params.get("state", "")
    if not state or len(state) > MAX_STATE:
        raise OAuthError("invalid_request", f"state is required (at most {MAX_STATE} characters).")
    scopes = tuple(sorted(set(params.get("scope", "").split())))
    if not scopes or not set(scopes) <= SCOPES.keys():
        raise OAuthError("invalid_scope", "Ask only for: " + " ".join(SCOPES))
    return AuthRequest(redirect_uri, state, challenge, scopes)


def redirect_to(redirect_uri: str, values: dict[str, str]) -> str:
    separator = "&" if urlsplit(redirect_uri).query else "?"
    return f"{redirect_uri}{separator}{urlencode(values)}"


def s256(verifier: str) -> str:
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )


async def create_code(pool: AsyncConnectionPool, who: Principal, request: AuthRequest) -> str:
    code = new_secret()
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        await repo.create_oauth_code(
            conn,
            digest(code),
            (who.user_id, who.workspace_id),
            (CLIENT_ID, request.redirect_uri, request.code_challenge, list(request.scopes)),
            CODE_TTL,
        )
    return code


async def exchange_code(
    pool: AsyncConnectionPool,
    code: str,
    verifier: str,
    redirect_uri: str,
    proof: dpop.Proof | None = None,
) -> Tokens:
    if not _VERIFIER.fullmatch(verifier):
        raise OAuthError("invalid_request", "code_verifier must be 43-128 characters (RFC 7636).")
    access, refresh = new_secret(), new_secret()
    found = None
    started = None
    if len(code) <= MAX_TOKEN:
        async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
            found = await repo.use_oauth_code(conn, digest(code))
            await _use_proof(conn, proof, keep=found is not None)
            if (
                found is not None
                and found[0] == CLIENT_ID
                and found[1] == redirect_uri
                and hmac.compare_digest(s256(verifier), found[2])
            ):
                pair = (digest(access), digest(refresh))
                jkt = proof.jkt if proof else None
                started = await repo.start_oauth_grant(conn, digest(code), pair, _TTLS, jkt)
    # Refused only after the commit, so a code that failed a check stays spent.
    if found is None or started is None:
        raise OAuthError("invalid_grant", "The code is wrong, used or expired.")
    await legal_log.record(
        "oauth.grant",
        "ok",
        actor_id=found[4],
        workspace_id=found[5],
        object_type="oauth_grant",
        object_id=started,
    )
    return Tokens(access, refresh, tuple(found[3]), proof.jkt if proof else None)


async def refresh(
    pool: AsyncConnectionPool, refresh_token: str, proof: dpop.Proof | None = None
) -> Tokens:
    """A bound grant needs a proof by its key; a Bearer grant needs none. A wrong or missing key
    is refused without spending the token or ending the grant."""
    access, new_refresh = new_secret(), new_secret()
    scopes = None
    jkt = proof.jkt if proof else None
    if len(refresh_token) <= MAX_TOKEN:
        pair = (digest(access), digest(new_refresh))
        old = digest(refresh_token)
        async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
            scopes = await repo.refresh_oauth(conn, old, CLIENT_ID, pair, _TTLS, jkt)
            await _use_proof(conn, proof, keep=scopes is not None)
    # Refused only after the commit, so reuse detection's revoke is kept.
    if scopes is None:
        raise OAuthError("invalid_grant", "The refresh token is wrong, used, expired or revoked.")
    return Tokens(access, new_refresh, tuple(scopes), jkt)


async def _use_proof(conn: AsyncConnection, proof: dpop.Proof | None, *, keep: bool) -> None:
    """Refuses a replayed proof, after the code or token lookup: the raise rolls that work back
    (also a reuse revoke), so a replay changes nothing. The proof's id is kept only when `keep`
    (the code or token was real); otherwise the check is undone, so strangers cannot fill the
    replay store."""
    if proof is None:
        return
    async with conn.transaction():  # a savepoint
        if not await repo.use_dpop_jti(conn, proof.jti_hash, dpop.REPLAY_TTL):
            raise OAuthError("invalid_dpop_proof", "This DPoP proof was used before.")
        if not keep:
            raise Rollback


async def revoke(pool: AsyncConnectionPool, token: str) -> None:
    if token and len(token) <= MAX_TOKEN:
        async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
            ended = await repo.revoke_oauth(conn, digest(token))
        if ended is not None:
            grant_id, user_id, workspace_id = ended
            await legal_log.record(
                "oauth.revoke",
                "ok",
                actor_id=user_id,
                workspace_id=workspace_id,
                object_type="oauth_grant",
                object_id=grant_id,
            )


async def principal_from_token(
    pool: AsyncConnectionPool, token: str, proof: dpop.Proof | None
) -> tuple[Principal, tuple[str, ...], str] | None:
    """None = no live token of this kind: a bound token needs a proof (the DPoP scheme), a Bearer
    token must come without one. Raises dpop.ProofError when the proof's key is not the token's,
    or the proof was used before."""
    if len(token) > MAX_TOKEN:
        return None
    token_hash = digest(token)
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        found = await repo.resolve_oauth_token(conn, token_hash)
        if found is None or (found[3] is None) != (proof is None):
            return None
        if proof is not None:
            if not hmac.compare_digest(str(found[3]), proof.jkt):
                raise dpop.ProofError("The proof is not signed by the token's key.")
            # Recorded only for a real token and the right key, so strangers cannot fill the store.
            if not await repo.use_dpop_jti(conn, proof.jti_hash, dpop.REPLAY_TTL):
                raise dpop.ProofError("This DPoP proof was used before.")
    user_id, workspace_id, scopes, _, client = found
    return Principal(user_id, workspace_id, token_hash), tuple(scopes), client

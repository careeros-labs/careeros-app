"""Connect Gmail: the Google side (authorization address, flow cookie, revoke).

Same code flow as Sign in with Google (identity/google.py: PKCE, state, nonce, the token swap and
the ID token checks); here the flow cookie also names the person who started it. Connecting asks
only for gmail.readonly, plus "openid email" to learn which mailbox it is. gmail.compose (drafts)
is asked for later, step by step, only when the person turns "Save reply drafts to Gmail" on, and
gmail.send only when a founder turns automatic simple replies on.
"""

import secrets
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlencode
from uuid import UUID

import httpx2

from careeros_api.identity import google
from careeros_api.settings import Settings

READONLY = "https://www.googleapis.com/auth/gmail.readonly"
# Google says this one can also send; CareerOS only ever calls drafts.create with it.
COMPOSE = "https://www.googleapis.com/auth/gmail.compose"
SEND = "https://www.googleapis.com/auth/gmail.send"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
PURPOSE = b"careeros gmail connect"


@dataclass(frozen=True)
class Flow:
    state: str
    nonce: str
    verifier: str
    user_id: str
    expires: int
    drafts: bool = False  # also asks for gmail.compose
    send: bool = False  # also asks for gmail.send (automatic replies)


def callback_url(settings: Settings) -> str:
    return settings.public_url.rstrip("/") + "/api/v1/mail/callback/google"


def new_flow(user_id: UUID, drafts: bool, send: bool = False) -> Flow:
    return Flow(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        verifier=secrets.token_urlsafe(48),
        user_id=str(user_id),
        expires=int(time.time()) + google.FLOW_SECONDS,
        drafts=drafts,
        send=send,
    )


def authorize_url(settings: Settings, flow: Flow) -> str:
    query = {
        "response_type": "code",
        "client_id": settings.google_client_id,
        "redirect_uri": callback_url(settings),
        "scope": " ".join(
            ["openid", "email", READONLY] + [COMPOSE] * flow.drafts + [SEND] * flow.send
        ),
        "state": flow.state,
        "nonce": flow.nonce,
        "code_challenge": google.challenge(flow.verifier),
        "code_challenge_method": "S256",
        # A refresh token comes only with offline access, and on a reconnect only after consent.
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    return f"{google.AUTHORIZE_URL}?{urlencode(query)}"


def seal(secret: bytes, flow: Flow) -> str:
    return google.pack(secret, PURPOSE, asdict(flow))


def unseal(secret: bytes, value: str | None) -> Flow | None:
    """The flow from the cookie, or None when it is missing, forged or older than 10 minutes."""
    try:
        flow = Flow(**google.unpack(secret, PURPOSE, value))
    except ValueError, TypeError:
        return None
    return flow if flow.expires > time.time() else None


async def revoke(http: httpx2.AsyncClient, token: str) -> bool:
    """Asks Google to forget the grant; False when Google could not be reached or said no."""
    try:
        answer = await http.post(REVOKE_URL, data={"token": token})
    except httpx2.HTTPError:
        return False
    return answer.status_code == 200

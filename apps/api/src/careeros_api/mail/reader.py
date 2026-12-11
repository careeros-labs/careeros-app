"""Read a Gmail mailbox: a fresh access token, which messages are new, and one message.

Only GET calls to the Gmail API, read-only. New mail, received or sent, is first looked at by its
From, To and Subject lines (format=metadata); only mail that may be job mail is fetched in full.
Drafts are never read. A busy answer (429, or
403 rateLimitExceeded) waits 1, 2, 4, then 8 seconds and asks again; still busy, the run stops and
the task is retried later. Message text is untrusted: it is only handed to the mail-to-jobs
parser and the mail rules, never followed or obeyed.
"""

import base64
import binascii
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.utils import formataddr, getaddresses
from typing import Any

import httpx2

from careeros_api import mailrules
from careeros_api.identity.google import TOKEN_URL
from careeros_api.mailjobs import Message
from careeros_api.settings import Settings

API = "https://gmail.googleapis.com/gmail/v1/users/me"
BACKOFF = (1, 2, 4, 8)
_BUSY = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
# A part bigger than this is not a job mail worth reading; the parser cuts text far shorter anyway.
_MAX_PART = 2_000_000
DRAFT = "DRAFT"
SENT = "SENT"
# A Gmail listing gives ids only, newest first, so past this many the oldest mails of the window
# are left unread (a partial read, not resumable: the newest 20,000 are read, the rest are never
# listed): which of them are job mail is not known without reading each one.
# shortcut: newest 20,000 mails of any kind (27 a day for two years); list with a job-mail search
# query first if real mailboxes get near that.
MAX_LISTED = 20_000

type Sleep = Callable[[float], Awaitable[None]]
type Params = dict[str, str | int | list[str]]


class ReconnectNeededError(Exception):
    """Google no longer accepts the grant: the person must connect the mailbox again."""


class GmailBusyError(Exception):
    """Gmail kept answering "too many requests"; try the run again later."""


class GmailError(Exception):
    """Gmail answered with an error we cannot fix by waiting."""


@dataclass(frozen=True)
class Fetched:
    provider_id: str
    thread_id: str | None
    snippet: str
    body: str  # the plain text, or the HTML when there is no plain text
    message: Message
    rules: mailrules.Message  # every text part and the headers the mail rules read
    sent: bool = False  # the person sent it; then the sender fields hold who it went to


@dataclass(frozen=True)
class FirstLook:
    sender: str
    subject: str
    thread_id: str | None
    to: str = ""  # the first address it went to
    sent: bool = False


async def access_token(settings: Settings, http: httpx2.AsyncClient, refresh_token: str) -> str:
    secret = settings.google_client_secret
    form = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": settings.google_client_id or "",
        "client_secret": secret.get_secret_value() if secret else "",
    }
    answer = await http.post(TOKEN_URL, data=form)
    body = json_of(answer)
    if answer.status_code in (400, 401) and body.get("error") in (
        "invalid_grant",
        "unauthorized_client",
    ):
        raise ReconnectNeededError
    token = body.get("access_token")
    if answer.status_code != 200 or not isinstance(token, str):
        raise GmailError(f"token {answer.status_code}")
    return token


@dataclass(frozen=True)
class Gmail:
    http: httpx2.AsyncClient
    token: str = field(repr=False)
    sleep: Sleep

    async def get(self, path: str, params: Params) -> dict[str, Any] | None:
        """The answer, or None for 404 (gone, or a history id too old)."""
        for wait in (*BACKOFF, None):
            answer = await self.http.get(
                API + path, params=params, headers={"Authorization": f"Bearer {self.token}"}
            )
            if answer.status_code == 200:
                return json_of(answer)
            if not busy(answer):
                break
            if wait is None:
                raise GmailBusyError
            await self.sleep(wait)
        if answer.status_code == 404:
            return None
        if answer.status_code == 401:
            raise ReconnectNeededError
        raise GmailError(f"gmail {answer.status_code}")

    async def history_id(self) -> str:
        profile = await self.get("/profile", {})
        return str((profile or {}).get("historyId", ""))[:40]

    async def recent(self, months: int) -> list[str]:
        """Ids of the last `months` months of mail, received and sent (drafts left out), oldest
        first; the newest MAX_LISTED when there are more."""
        ids: list[str] = []
        params: Params = {"q": f"newer_than:{months}m -in:drafts", "maxResults": 500}
        while len(ids) < MAX_LISTED:
            page = await self.get("/messages", params) or {}
            ids += _ids(page.get("messages"))
            if not isinstance(page.get("nextPageToken"), str):
                break
            params["pageToken"] = page["nextPageToken"]
        return list(reversed(list(dict.fromkeys(ids))[:MAX_LISTED]))

    async def added_since(self, start: str) -> tuple[list[str], str] | None:
        """Ids of all mail added since `start`, oldest first, and the history id they lead to;
        None when Gmail no longer has history that old."""
        ids: list[str] = []
        params: Params = {
            "startHistoryId": start,
            "historyTypes": "messageAdded",
            "maxResults": 500,
        }
        while True:
            page = await self.get("/history", params)
            if page is None:
                return None
            for record in page.get("history") or []:
                added = record.get("messagesAdded") if isinstance(record, dict) else None
                ids += _ids([a.get("message") for a in added or [] if isinstance(a, dict)])
            if not isinstance(page.get("nextPageToken"), str) or len(ids) >= MAX_LISTED:
                break
            params["pageToken"] = page["nextPageToken"]
        return list(dict.fromkeys(ids))[:MAX_LISTED], str(page.get("historyId", start))[:40]

    async def first_look(self, provider_id: str) -> FirstLook | None:
        """From, To, Subject and thread only, or None when the mail is gone or a draft."""
        raw = await self.get(
            f"/messages/{provider_id}",
            {"format": "metadata", "metadataHeaders": ["From", "To", "Subject"]},
        )
        labels = raw.get("labelIds") if raw else None
        if raw is None or DRAFT in (labels or []):
            return None
        headers = _headers(raw.get("payload") or {})
        thread = raw.get("threadId")
        return FirstLook(
            headers.get("from", "")[:300],
            headers.get("subject", "")[:300],
            thread[:64] if isinstance(thread, str) else None,
            _first_address(headers.get("to", ""))[:300],
            SENT in (labels or []),
        )

    async def message(self, provider_id: str) -> Fetched | None:
        raw = await self.get(f"/messages/{provider_id}", {"format": "full"})
        return parse(raw) if raw else None


def parse(raw: dict[str, Any]) -> Fetched | None:
    """One Gmail message (format=full) as the parser's Message; None for a draft. For mail the
    person sent, the sender is the first address it went to: the other side of the talk."""
    labels = raw.get("labelIds") or []
    message_id = raw.get("id")
    if not isinstance(message_id, str) or DRAFT in labels:
        return None
    payload = raw.get("payload") or {}
    headers = _headers(payload)
    sent = SENT in labels
    if sent:
        headers["from"] = _first_address(headers.get("to", ""))
    text, html = _part(payload, "text/plain"), _part(payload, "text/html")
    # When Gmail got it: the sender's Date line can say anything (2000, 2099).
    received = _received(raw.get("internalDate"))
    msg = Message(
        sender=headers.get("from", "")[:300],
        subject=headers.get("subject", "")[:300],
        date=received,
        text=text,
        html=html,
    )
    thread = raw.get("threadId")
    rules = mailrules.parse_gmail(payload, received)
    return Fetched(
        provider_id=message_id[:64],
        thread_id=thread[:64] if isinstance(thread, str) else None,
        snippet=str(raw.get("snippet", ""))[:300],
        body=text or html,
        message=msg,
        rules=replace(rules, sender=msg.sender) if sent else rules,
        sent=sent,
    )


def _part(part: dict[str, Any], mime: str, depth: int = 0) -> str:
    """The first part of this type, decoded; attachments are never read."""
    if depth > 10:
        return ""
    if part.get("mimeType") == mime and not part.get("filename"):
        data = (part.get("body") or {}).get("data")
        if isinstance(data, str) and len(data) <= _MAX_PART:
            try:
                return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
                    "utf-8", "replace"
                )
            except binascii.Error, ValueError:
                return ""
    for child in part.get("parts") or []:
        if isinstance(child, dict) and (found := _part(child, mime, depth + 1)):
            return found
    return ""


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {
        str(h.get("name", "")).lower(): str(h.get("value", ""))
        for h in payload.get("headers") or []
        if isinstance(h, dict)
    }


def _received(internal: object) -> datetime:
    now = datetime.now(UTC)
    try:
        return min(now, datetime.fromtimestamp(int(str(internal)) / 1000, UTC))
    except ValueError, OverflowError, OSError:
        return now


def _first_address(header: str) -> str:
    """ "Name <address>" of the first address in a To line; several in one line are common."""
    found = getaddresses([header[:2000]])
    return formataddr(found[0]) if found and found[0][1] else ""


def _ids(items: object) -> list[str]:
    """History records carry labels; a draft is left out."""
    if not isinstance(items, list):
        return []
    return [
        i["id"][:64]
        for i in items
        if isinstance(i, dict)
        and isinstance(i.get("id"), str)
        and DRAFT not in (i.get("labelIds") or [])
    ]


def busy(answer: httpx2.Response) -> bool:
    if answer.status_code == 429:
        return True
    if answer.status_code != 403:
        return False
    error = json_of(answer).get("error")
    errors = error.get("errors") if isinstance(error, dict) else None
    return isinstance(errors, list) and any(
        isinstance(e, dict) and e.get("reason") in _BUSY for e in errors
    )


def json_of(answer: httpx2.Response) -> dict[str, Any]:
    try:
        body = answer.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}

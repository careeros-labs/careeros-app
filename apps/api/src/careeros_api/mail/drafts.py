"""Put a reply into the person's Gmail Drafts folder, or send an automatic simple reply.

A draft: the person opens it in Gmail, checks it and presses Send. An automatic reply is sent
only by the outbox worker, after its Undo window and every rule (outbox.py). Each write is made
once: a second try after an unclear answer could leave two drafts or send twice. The reply goes
to the one address the mail came from, in the mail's own thread, as plain text with no links and
no attachments.
"""

import base64
import re
from email.message import EmailMessage
from email.policy import SMTP
from typing import Any

from careeros_api.mail.reader import API, Gmail, GmailError, ReconnectNeededError, busy, json_of

DRAFTS_LINK = "https://mail.google.com/mail/#drafts"
_LINK = re.compile(r"(?:https?://|www\.)\S*", re.I)
_ADDRESS = re.compile(r"[^@\s,;:<>()\"\[\]\\]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")
_MESSAGE_ID = re.compile(r"<[!-;=?-~]{3,250}>")  # printable, no spaces, no < or >


class ScopeMissingError(Exception):
    """Google refused the write: CareerOS no longer has the permission to make drafts or send."""


def without_links(text: str) -> str:
    return _LINK.sub("", text)


def reply(to: str, subject: str, text: str, message_id: str | None) -> bytes | None:
    """The reply as a mail, or None when the address is not one plain address."""
    if not _ADDRESS.fullmatch(to):
        return None
    msg = EmailMessage(policy=SMTP)
    msg["To"] = to
    msg["Subject"] = subject if subject[:3].lower() == "re:" else f"Re: {subject}"
    if message_id:
        msg["In-Reply-To"] = message_id
        msg["References"] = message_id
    msg.set_content(without_links(text))
    return msg.as_bytes()


async def original(gmail: Gmail, provider_id: str) -> tuple[str | None, str | None] | None:
    """The mail's thread and Message-ID, or None when it is no longer in Gmail."""
    raw = await gmail.get(
        f"/messages/{provider_id}", {"format": "metadata", "metadataHeaders": ["Message-ID"]}
    )
    if raw is None:
        return None
    headers = (raw.get("payload") or {}).get("headers") or []
    found = [h.get("value", "") for h in headers if str(h.get("name", "")).lower() == "message-id"]
    message_id = found[0].strip() if found else ""
    thread = raw.get("threadId")
    return (
        thread[:64] if isinstance(thread, str) else None,
        message_id if _MESSAGE_ID.fullmatch(message_id) else None,
    )


async def create(gmail: Gmail, raw: bytes, thread_id: str | None) -> str:
    """Gmail's id of the new draft."""
    return await _write(gmail, "/drafts", {"message": _message(raw, thread_id)}, "drafts")


async def send(gmail: Gmail, raw: bytes, thread_id: str) -> str:
    """Sends the reply in its thread; Gmail's id of the sent mail."""
    return await _write(gmail, "/messages/send", _message(raw, thread_id), "send")


def _message(raw: bytes, thread_id: str | None) -> dict[str, Any]:
    message: dict[str, Any] = {"raw": base64.urlsafe_b64encode(raw).decode()}
    if thread_id:
        message["threadId"] = thread_id
    return message


async def _write(gmail: Gmail, path: str, body: dict[str, Any], what: str) -> str:
    answer = await gmail.http.post(
        f"{API}{path}", json=body, headers={"Authorization": f"Bearer {gmail.token}"}
    )
    if answer.status_code == 401:
        raise ReconnectNeededError
    if answer.status_code == 403 and not busy(answer):
        raise ScopeMissingError
    found = json_of(answer).get("id") if answer.status_code == 200 else None
    if not isinstance(found, str) or not found:
        raise GmailError(f"{what} {answer.status_code}")
    return found[:200]

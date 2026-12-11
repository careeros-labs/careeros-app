"""Put a reply into the person's Gmail Drafts folder. The person opens it in Gmail, checks it and
presses Send; CareerOS never sends.

The only Gmail call here that writes is drafts.create, made once: a second try after an unclear
answer could leave two drafts. The reply goes to the one address the mail came from, in the
mail's own thread, as plain text with no links and no attachments.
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
    """Google refused the draft: CareerOS no longer has the permission to make drafts."""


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
    message: dict[str, Any] = {"raw": base64.urlsafe_b64encode(raw).decode()}
    if thread_id:
        message["threadId"] = thread_id
    answer = await gmail.http.post(
        f"{API}/drafts",
        json={"message": message},
        headers={"Authorization": f"Bearer {gmail.token}"},
    )
    if answer.status_code == 401:
        raise ReconnectNeededError
    if answer.status_code == 403 and not busy(answer):
        raise ScopeMissingError
    draft_id = json_of(answer).get("id") if answer.status_code == 200 else None
    if not isinstance(draft_id, str):
        raise GmailError(f"drafts {answer.status_code}")
    return draft_id[:200]

# Parts ported from the old CareerOS inbox/intake.py (parse_eml, drop_style_script, unquoted).
"""One email as plain data, and safe ways to read its text.

Mail text is untrusted: these functions only read it. Every text is cut to a fixed size before
any pattern runs, and every pattern is linear, so hostile mail cannot make the rules slow."""

import base64
import binascii
import email
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from email.message import Message as EmailPart
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from itertools import islice
from typing import Any

from careeros_api.jobs.text import MAX_TEXT, html_to_text

MAX_HEADER = 2_000
# Gmail's Authentication-Results grows with each signature the mail carries; at most this many
# headers of this size are kept.
MAX_AUTH = 8_000
MAX_AUTH_HEADERS = 20
# Characters of each body the rules read. A real job mail is far shorter; the cap keeps every
# rule fast on hostile mail (all rules together stay well under a second).
RULES_TEXT = 50_000
MAX_CALENDAR = 256_000
MAX_ATTACHMENTS = 50
MAX_PARTS = 500
QUOTE = 160
_AUTH = "authentication-results"


@dataclass(frozen=True)
class Attachment:
    name: str
    content_type: str
    data: bytes = b""  # kept only for calendar files; the rules read no other file


@dataclass(frozen=True)
class Message:
    sender: str  # the From header, e.g. "Lee Park <lee@juniper.example>"
    subject: str = ""
    text: str = ""
    html: str = ""
    reply_to: str = ""
    to: str = ""
    date: datetime | None = None
    attachments: tuple[Attachment, ...] = ()
    auto_reply: bool = False  # "Auto-Submitted: auto-replied": an answer a machine sent to you
    automatic: bool = False  # any sign a machine sent it (Auto-Submitted, Precedence, List-*)
    truncated: bool = False  # a size, part or nesting limit stopped the reading early
    # Every Authentication-Results header, topmost first; None when the headers were not read.
    auth_results: tuple[str, ...] | None = None


def parse_eml(raw: bytes) -> Message:
    """The bytes of one .eml file (or Gmail's raw format) as a Message. Never raises on a bad
    date, a broken header or an unknown character set; those parts are left empty or read as
    UTF-8."""
    # compat32 leaves header values as text: the newer header parser is slow and recursive
    # on hostile headers.
    try:
        m, nested_too_deep = email.message_from_bytes(raw, policy=policy.compat32), False
    except RecursionError:  # parts nested thousands deep: only the headers are read
        m, nested_too_deep = BytesParser(policy=policy.compat32).parsebytes(raw, True), True
        m.set_payload("")
    body = _Body()
    parts, cut = _parts(m)
    for part in parts:
        body.add(part)
    text, text_cut = _joined(body.plain)
    html, html_cut = _joined(body.html)
    auto_reply, automatic = machine_signs(lambda name: _header(m, name))
    return Message(
        sender=_header(m, "from"),
        subject=_header(m, "subject"),
        text=text,
        html=html,
        reply_to=_header(m, "reply-to"),
        to=_header(m, "to"),
        date=_date(_header(m, "date")),
        attachments=tuple(body.attachments),
        auto_reply=auto_reply,
        automatic=automatic,
        truncated=nested_too_deep or cut or text_cut or html_cut or body.cut,
        auth_results=_auth_results(m.get_all(_AUTH) or []),
    )


def _auth_results(values: Iterable[object]) -> tuple[str, ...]:
    """The first MAX_AUTH_HEADERS values, each cut to MAX_AUTH and unfolded to one line."""
    return tuple(" ".join(str(v)[:MAX_AUTH].split()) for v in islice(values, MAX_AUTH_HEADERS))


def machine_signs(header: Callable[[str], str]) -> tuple[bool, bool]:
    """(auto_reply, automatic) from a mail's headers; header(name) gives one header's value, or
    "" when the mail has none."""
    auto = header("auto-submitted").lower()
    automatic = (
        auto not in ("", "no")
        or bool(header("x-autoreply") or header("list-unsubscribe"))
        or header("precedence").lower() in ("bulk", "list", "junk")
    )
    return auto.startswith("auto-replied"), automatic


def parse_gmail(payload: dict[str, Any], received: datetime) -> Message:
    """One Gmail message's payload (format=full) as a Message. Gmail leaves out the data of most
    files there, so only calendar files sent inline are read; received is when Gmail got it."""
    listed = [h for h in payload.get("headers") or [] if isinstance(h, dict)]
    headers = {
        str(h.get("name", "")).lower(): " ".join(str(h.get("value", ""))[:MAX_HEADER].split())
        for h in listed
    }
    auth = (h.get("value", "") for h in listed if str(h.get("name", "")).lower() == _AUTH)
    leaves, cut = _gmail_leaves(payload)
    plain: list[str] = []
    html: list[str] = []
    calendars: list[Attachment] = []
    for part in leaves:
        kind, name = str(part.get("mimeType", "")).lower(), str(part.get("filename") or "")
        if kind == "text/calendar" or name.lower().endswith(".ics"):
            data = _gmail_data(part, MAX_CALENDAR)
            if data and len(calendars) < MAX_ATTACHMENTS:
                calendars.append(Attachment(name[:MAX_HEADER], "text/calendar", data))
        elif not name and kind in ("text/plain", "text/html"):
            data = _gmail_data(part, MAX_TEXT * 4)
            cut |= data is None
            (html if kind == "text/html" else plain).append(
                (data or b"").decode("utf-8", "replace")
            )
    text, text_cut = _joined(plain)
    markup, html_cut = _joined(html)
    auto_reply, automatic = machine_signs(lambda name: headers.get(name, ""))
    return Message(
        sender=headers.get("from", ""),
        subject=headers.get("subject", ""),
        text=text,
        html=markup,
        reply_to=headers.get("reply-to", ""),
        to=headers.get("to", ""),
        date=received,
        attachments=tuple(calendars),
        auto_reply=auto_reply,
        automatic=automatic,
        truncated=cut or text_cut or html_cut,
        auth_results=_auth_results(auth),
    )


def _gmail_leaves(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """The leaf parts, without recursion, at most MAX_PARTS; and whether some were left unread."""
    stack, seen, leaves = [payload], 0, list[dict[str, Any]]()
    while stack and seen < MAX_PARTS:
        part, seen = stack.pop(), seen + 1
        children = part.get("parts")
        if isinstance(children, list) and children:
            stack.extend(c for c in reversed(children) if isinstance(c, dict))
        else:
            leaves.append(part)
    return leaves, bool(stack)


def _gmail_data(part: dict[str, Any], limit: int) -> bytes | None:
    """The part's bytes; b"" when Gmail sent none, None when they are larger than limit."""
    data = (part.get("body") or {}).get("data")
    if not isinstance(data, str):
        return b""
    if len(data) > limit * 4 // 3 + 4:
        return None
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except binascii.Error, ValueError:
        return b""


@dataclass
class _Body:
    """Every text part is read: the second plain part or a note.txt can carry the request."""

    plain: list[str] = field(default_factory=list)
    html: list[str] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)
    cut: bool = False

    def add(self, part: EmailPart) -> None:
        kind, name = part.get_content_type(), _filename(part)
        if kind == "text/html":
            self.html.append(self._text(part))
        elif kind.startswith("text/") and kind != "text/calendar":
            self.plain.append(self._text(part))
        if (kind == "text/calendar" or name) and len(self.attachments) < MAX_ATTACHMENTS:
            self.attachments.append(_attachment(part, kind, name))

    def _text(self, part: EmailPart) -> str:
        text, cut = _content(part)
        self.cut |= cut
        return text


def _joined(texts: list[str]) -> tuple[str, bool]:
    joined = "\n".join(texts)
    return joined[:MAX_TEXT], len(joined) > MAX_TEXT


def address_of(header: str) -> tuple[str, str]:
    """(display name, lower-case address) of a From or Reply-To header; empty when unreadable."""
    try:
        name, address = parseaddr(header[:MAX_HEADER])
    except RecursionError:  # the standard parser recurses once per ":" group
        return "", ""
    return name, address.lower()


def _parts(m: EmailPart) -> tuple[list[EmailPart], bool]:
    """The leaf parts, without recursion (hostile mail nests thousands of levels), at most
    MAX_PARTS of them, each with its type headers cut to MAX_HEADER; and whether some were
    left unread."""
    stack, seen, leaves = [m], 0, list[EmailPart]()
    while stack and seen < MAX_PARTS:
        part, seen = stack.pop(), seen + 1
        for name in ("content-type", "content-disposition"):
            if len(value := str(part.get(name, ""))) > MAX_HEADER:
                part.replace_header(name, value[:MAX_HEADER])
        payload = part.get_payload()
        if isinstance(payload, list):
            stack.extend(p for p in reversed(payload) if isinstance(p, EmailPart))
        else:
            leaves.append(part)
    return leaves, bool(stack)


def _header(m: EmailPart, name: str) -> str:
    value = " ".join(str(m.get(name, ""))[:MAX_HEADER].split())
    try:
        return str(make_header(decode_header(value)))[:MAX_HEADER]
    except HeaderParseError, LookupError, UnicodeError, ValueError:  # shown as written
        return value


def _filename(part: EmailPart) -> str:
    try:
        return str(part.get_filename() or "")[:MAX_HEADER]
    except LookupError, UnicodeError, ValueError:
        return ""


def _content(part: EmailPart) -> tuple[str, bool]:
    """The part's text, and whether it was cut at MAX_TEXT."""
    payload = part.get_payload(decode=True)
    if not isinstance(payload, bytes):
        return "", False
    data = payload[: MAX_TEXT * 4]  # at most 4 bytes a character
    try:
        text = data.decode(part.get_content_charset() or "utf-8", "replace")
    except LookupError:  # an unknown character set
        text = data.decode("utf-8", "replace")
    return text[:MAX_TEXT], len(text) > MAX_TEXT or len(payload) > len(data)


def _attachment(part: EmailPart, kind: str, name: str) -> Attachment:
    data = part.get_payload(decode=True) if kind == "text/calendar" else b""
    keep = isinstance(data, bytes) and len(data) <= MAX_CALENDAR
    return Attachment(name, kind, data if keep and isinstance(data, bytes) else b"")


def _date(value: str) -> datetime | None:
    try:
        sent = parsedate_to_datetime(value)
    except ValueError, TypeError, IndexError:
        return None
    return (sent if sent.tzinfo else sent.replace(tzinfo=UTC)).astimezone(UTC)


TAG = re.compile(r"<[^<>]+>")  # stops at the next "<": linear time on "<<<<" text
STYLE_OPEN = re.compile(r"(?i)<(style|script)\b")
STYLE_CLOSE = {kind: re.compile(rf"(?i)</{kind}\s*>") for kind in ("style", "script")}


def drop_style_script(text: str) -> str:
    """Remove closed <style>/<script> blocks in linear time: once one kind has no closing tag
    left, its later openers are skipped instead of searched to the end again."""
    out, pos, unclosed = [], 0, set[str]()
    for start in STYLE_OPEN.finditer(text):
        kind = start[1].casefold()
        if start.start() < pos or kind in unclosed:
            continue
        end = STYLE_CLOSE[kind].search(text, start.end())
        if not end:
            unclosed.add(kind)
            continue
        out.append(text[pos : start.start()] + " ")
        pos = end.end()
    return "".join(out) + text[pos:]


_ANY_TAG = re.compile(r"<(/?)([a-zA-Z][\w:-]{0,30})([^<>]*)>")
_HIDDEN = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|(?:font-size|opacity)\s*:\s*0(?![.\d]*[1-9])"
    r"|\shidden(?=[\s=/]|$)",
    re.I,
)
_VOID = frozenset({"br", "img", "hr", "meta", "input", "link", "area", "base", "col", "wbr"})


def drop_hidden(html: str) -> str:
    """Remove elements a reader cannot see (display:none, zero size, the hidden attribute), so
    hidden words cannot change a label. A hidden element that is never closed is kept."""
    out, pos = [], 0
    hiding: tuple[str, int, int] | None = None  # tag name, open depth, where it starts
    for tag in _ANY_TAG.finditer(html):
        closing, name = tag[1] == "/", tag[2].lower()
        if hiding is None:
            if not closing and name not in _VOID and _HIDDEN.search(tag[3]):
                hiding = (name, 1, tag.start())
            continue
        if name == hiding[0]:
            depth = hiding[1] + (-1 if closing else 1)
            hiding = (name, depth, hiding[2])
            if depth == 0:
                out.append(html[pos : hiding[2]] + " ")
                pos, hiding = tag.end(), None
    return "".join(out) + html[pos:]


def visible_text(message: Message) -> str:
    """What the person sees: the HTML body without hidden parts when there is one, else the
    plain body."""
    if message.html.strip():
        return html_to_text(drop_hidden(drop_style_script(message.html[:MAX_TEXT])))[:RULES_TEXT]
    return message.text[:RULES_TEXT]


def too_large(message: Message) -> bool:
    """True when some of the mail lies beyond what the rules read, so a check could miss it."""
    html = html_to_text(drop_style_script(message.html[:MAX_TEXT])) if message.html else ""
    return (
        message.truncated
        or len(message.text) > RULES_TEXT
        or len(message.html) > MAX_TEXT
        or len(html) > RULES_TEXT
    )


def all_text(message: Message) -> str:
    """Subject and every body, hidden parts and quoted history included: the safety checks read
    all of it."""
    html = html_to_text(drop_style_script(message.html[:MAX_TEXT])) if message.html else ""
    return f"{message.subject[:MAX_HEADER]}\n{message.text[:RULES_TEXT]}\n{html[:RULES_TEXT]}"


QUOTE_START = re.compile(
    r"^(on .{3,200} wrote:|-{2,} ?original message ?-{2,}|from: .+)$", re.I | re.M
)


def unquoted(body: str) -> str:
    """Drop quoted history: lines starting with '>' and everything after 'On ... wrote:' or
    'Original message'."""
    cut = QUOTE_START.search(body)
    body = body[: cut.start()] if cut else body
    return "\n".join(line for line in body.splitlines() if not line.lstrip().startswith(">"))


_LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){5,}")


def quote(text: str, start: int, end: int) -> str:
    """The words around text[start:end] on their own line, at most QUOTE characters, with long
    numbers (an SSN, an account) replaced, so a quote never carries a secret."""
    begin = max(text.rfind("\n", 0, start) + 1, start - 60)
    stop = text.find("\n", end, end + QUOTE)
    stop = min(end + QUOTE, len(text)) if stop < 0 else stop
    words = " ".join(text[begin:stop].split())
    return _LONG_NUMBER.sub("[number]", words)[:QUOTE]

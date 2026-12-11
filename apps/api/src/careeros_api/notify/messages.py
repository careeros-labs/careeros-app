"""CO-NTF-05: every notification CareerOS sends is a message code + parameters, rendered at send
time in the person's time zone (English only at launch). A push text makes sense on its own and
never holds a mail body, a job description or resume text. A missing parameter or an unknown code
raises: the caller sends nothing rather than half-filled text."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

PUSH_MAX = 120
# Parameters that may hold someone's words: never in a push text.
NEVER_IN_PUSH = frozenset(
    {"body", "sections", "answer", "description", "mail_text", "resume", "quote"}
)


@dataclass(frozen=True)
class Message:
    subject: str
    body: str
    push: str | None = None


@dataclass(frozen=True)
class Rendered:
    subject: str
    body: str
    push: str | None


CATALOG: dict[str, Message] = {
    "SIGN_IN_LINK": Message(
        subject="Your CareerOS sign-in link",
        body="Click to sign in to CareerOS. The link works once and expires in {minutes} minutes,"
        " at {expires}.\n\n{link}\n\nIf you did not ask for this, you can ignore this email.",
    ),
    "ALERT_DIGEST": Message(
        subject="{count} new {jobs} for your saved searches",
        body="{sections}You get this email because alerts are on for these saved searches.\n"
        "Stop these emails: {stop_link}",
        push="{count} new {jobs} for your saved searches. Open CareerOS to see them.",
    ),
    "SUPPORT_ANSWER": Message(
        subject="CareerOS support answered your question",
        body="Hello,\n\n{answer}\n\nSee the whole conversation or answer here: {link}\n\n"
        "CareerOS support",
        push="CareerOS support answered your question. Open CareerOS to read it.",
    ),
    "WITHDRAWAL_NOTE_DRAFT": Message(
        subject="Withdrawing my application: {job_title}",
        body="Hello,\n\nThank you for your time on the {job_title} role at {company}. I have"
        " accepted another position, so I am withdrawing my application. I appreciate your"
        " consideration and wish you well with the search.\n\nBest regards",
    ),
    "ROUND_THANK_YOU": Message(
        subject="Thank you for speaking with me about the {role} role",
        body="{greeting}\n\nThank you for your time speaking with me about the {role} role at"
        " {company}.{topic_line} I remain interested in the role.\n\nThank you,",
    ),
    "ROUND_FOLLOW_UP": Message(
        subject="Following up on the {role} role",
        body="{greeting}\n\nI am following up on our conversation about the {role} role at"
        " {company}. Is there any update on the next steps?\n\nThank you,",
    ),
}


def render(code: str, *, zone: ZoneInfo | None = None, **params: Any) -> Rendered:
    """The message in the person's zone (UTC when it is not known yet). KeyError when the code or a
    parameter is missing; then nothing is sent."""
    message = CATALOG[code]
    values = {k: _shown(v, zone or UTC) for k, v in params.items()}
    push = message.push.format_map(values) if message.push is not None else None
    if push is not None and len(push) > PUSH_MAX:
        push = push[: PUSH_MAX - 1].rstrip() + "…"
    return Rendered(message.subject.format_map(values), message.body.format_map(values), push)


def _shown(value: Any, zone: ZoneInfo | Any) -> Any:
    if isinstance(value, datetime):
        local = value.astimezone(zone)
        return f"{local:%b} {local.day}, {local.year} {local:%I:%M %p %Z}".replace(" 0", " ")
    return value

"""Outgoing system email (sign-in links, notices). One small interface; providers plug in later."""

import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol
from uuid import uuid7


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    body: str


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


@dataclass
class MemoryMailer:
    """For tests: keeps every sent email in a list."""

    sent: list[Email] = field(default_factory=list)

    def send(self, email: Email) -> None:
        self.sent.append(email)


@dataclass
class FileMailer:
    """For local dev: one file per email in a git-ignored folder, so links never reach the logs."""

    folder: Path

    def send(self, email: Email) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        text = f"To: {email.to}\nSubject: {email.subject}\n\n{email.body}\n"
        (self.folder / f"{uuid7().hex}.txt").write_text(text)


@dataclass
class SmtpMailer:
    """Sends through an SMTP server over STARTTLS (for example Gmail with an app password)."""

    host: str
    port: int
    user: str
    password: str
    sender: str

    def send(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.body)
        with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
            # The default context checks the certificate; without it anyone in between could read
            # the password and every sign-in link.
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(self.user, self.password)
            smtp.send_message(message)

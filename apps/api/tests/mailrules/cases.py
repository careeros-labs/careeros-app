"""Fictional mail for the mail rules (fixtures/mail_rules.json), built into Message objects."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from careeros_api.mailrules import Attachment, Message

CASES: dict[str, list[dict[str, Any]]] = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "mail_rules.json").read_text()
)


def message(case: dict[str, Any]) -> Message:
    ics = case.get("ics")
    return Message(
        sender=case.get("from", "Lee <lee@juniper.example>"),
        reply_to=case.get("reply_to", ""),
        subject=case.get("subject", ""),
        text=case.get("text", ""),
        html=case.get("html", ""),
        date=datetime.fromisoformat(case.get("date", "2027-03-01T15:00:00+00:00")),
        attachments=(Attachment("invite.ics", "text/calendar", ics.encode()),) if ics else (),
        auto_reply=case.get("auto") == "auto-replied",
        automatic=bool(case.get("auto") or case.get("list")),
    )


def named(cases: list[dict[str, Any]]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("case", cases, ids=[c["name"] for c in cases])

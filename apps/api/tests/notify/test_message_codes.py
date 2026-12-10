"""CO-NTF-05: every notification is a message code + parameters, rendered at send time in the
person's time zone (English only at launch). Push text makes sense alone and never holds mail
bodies, job descriptions or resume text. Fictional data."""

import ast
import string
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from careeros_api.notify import messages
from careeros_api.notify.messages import CATALOG, PUSH_MAX, render

SRC = Path(messages.__file__).resolve().parents[1]


def fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_co_ntf_05_every_code_is_complete_and_push_is_short_and_safe() -> None:
    for code, message in CATALOG.items():
        assert code.isupper(), code
        assert message.subject, code
        assert message.body, code
        if message.push is not None:
            assert not fields(message.push) & messages.NEVER_IN_PUSH, code
            names = fields(message.subject) | fields(message.body) | fields(message.push)
            long: dict[str, Any] = {name: "x" * 40 for name in names}
            assert len(render(code, **long).push or "") <= PUSH_MAX, code


def test_co_ntf_05_dates_are_written_in_the_persons_zone_at_send_time() -> None:
    at = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)
    chicago = render(
        "SIGN_IN_LINK", link="x", minutes=15, zone=ZoneInfo("America/Chicago"), expires=at
    )
    kolkata = render(
        "SIGN_IN_LINK", link="x", minutes=15, zone=ZoneInfo("Asia/Kolkata"), expires=at
    )
    assert "9:30 AM CST" in chicago.body
    assert "9:00 PM IST" in kolkata.body


def test_co_ntf_05_a_missing_parameter_is_an_error_never_a_blank() -> None:
    with pytest.raises(KeyError):
        render("ALERT_DIGEST", count=2)


def test_co_ntf_05_every_email_in_the_app_comes_from_a_message_code() -> None:
    """No Email(...) is built with its own subject text: it comes from render()."""
    found = []
    for path in SRC.rglob("*.py"):
        if path.parent.name == "notify":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("Email"):
                subject = next((k.value for k in node.keywords if k.arg == "subject"), None)
                if isinstance(subject, (ast.Constant, ast.JoinedStr)):
                    found.append(str(path.relative_to(SRC)))
    assert found == []


def test_co_ntf_05_the_sign_in_mail_states_the_real_link_lifetime() -> None:
    from careeros_api.identity.service import LINK_TTL

    text = render(
        "SIGN_IN_LINK",
        link="x",
        minutes=int(LINK_TTL.total_seconds() // 60),
        expires=datetime(2026, 12, 10, tzinfo=UTC),
    )
    assert f"expires in {int(LINK_TTL.total_seconds() // 60)} minutes" in text.body

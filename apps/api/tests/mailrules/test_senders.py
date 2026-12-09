"""Sender checks: each sign that the sender is not who it says comes with a plain reason."""

from typing import Any

from careeros_api.mailrules import Message, may_draft, sender_checks
from tests.mailrules.cases import CASES, message, named


@named(CASES["senders"])
def test_e11_sender_checks(case: dict[str, Any]) -> None:
    flags = sender_checks(message(case))
    assert sorted(f.code for f in flags) == sorted(case["flags"])
    for f in flags:
        assert f.reason
        assert f.quote
        assert "fraud" not in f.reason.lower()


def test_e11_an_unreadable_sender_is_a_flag_and_blocks_the_draft() -> None:
    for sender in ("", "::::", "Recruiting Team", "<>"):
        m = Message(
            sender=sender,
            reply_to="boss@evil.example",
            text="I came across your profile. Are you open to a Java role?",
        )
        assert [f.code for f in sender_checks(m)] == ["sender_unreadable"], sender
        assert may_draft(m)[0] is False


def test_e11_reasons_say_which_domains() -> None:
    (flag,) = sender_checks(
        Message(sender="Priya <priya@quickhire.example>", reply_to="p.quickhire@gmail.com")
    )
    assert "gmail.com" in flag.reason
    assert "quickhire.example" in flag.reason

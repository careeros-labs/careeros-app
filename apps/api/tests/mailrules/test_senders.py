"""Sender checks: each sign that the sender is not who it says comes with a plain reason."""

from typing import Any

from careeros_api.mailrules import Message, sender_checks
from tests.mailrules.cases import CASES, message, named


@named(CASES["senders"])
def test_e11_sender_checks(case: dict[str, Any]) -> None:
    flags = sender_checks(message(case))
    assert sorted(f.code for f in flags) == sorted(case["flags"])
    for f in flags:
        assert f.reason
        assert f.quote
        assert "fraud" not in f.reason.lower()


def test_e11_no_address_means_no_checks() -> None:
    assert sender_checks(Message(sender="")) == []


def test_e11_reasons_say_which_domains() -> None:
    (flag,) = sender_checks(
        Message(sender="Priya <priya@quickhire.example>", reply_to="p.quickhire@gmail.com")
    )
    assert "gmail.com" in flag.reason
    assert "quickhire.example" in flag.reason

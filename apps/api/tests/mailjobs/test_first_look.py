"""The cheap first look at a mail's From and Subject lines: is it worth reading in full?"""

import pytest

from careeros_api.mailjobs import might_hold_jobs
from tests.mailjobs.mails import ALERTS, NEAR_MISSES, SAME_REQUIREMENT, VENDOR


@pytest.mark.parametrize(
    "message",
    [c.message for c in VENDOR] + SAME_REQUIREMENT + NEAR_MISSES + [a[1] for a in ALERTS],
)
def test_e5_e6_every_job_mail_passes_the_first_look(message: object) -> None:
    assert might_hold_jobs(message.sender, message.subject)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("sender", "subject"),
    [
        ("Mom <mom@family.example>", "Dinner on Sunday?"),
        ("Shop <orders@shop.example>", "Your order has shipped"),
        ("Bank <alerts@bank.example>", "Your statement is ready"),
        ("Friend <sam@mail.example>", "Photos from the trip"),
        ("News <news@paper.example>", "Morning briefing: markets rise"),
        ("LinkedIn <messages-noreply@linkedin.example>", "Lina sent you a message"),
    ],
)
def test_e5_e6_other_mail_is_not_read_in_full(sender: str, subject: str) -> None:
    assert not might_hold_jobs(sender, subject)

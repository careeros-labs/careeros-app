"""Interview invites become a proposed round (never saved by these rules), or a plain refusal."""

from datetime import datetime
from email.message import EmailMessage
from typing import Any

from careeros_api.mailrules import parse_eml, propose_interview
from tests.mailrules.cases import CASES, message, named

INVITES = CASES["invites"]


@named([c for c in INVITES if "want" in c])
def test_e12_invites_become_a_proposal(case: dict[str, Any]) -> None:
    proposal, reason = propose_interview(message(case))
    assert proposal is not None, reason
    want = case["want"]
    assert proposal.starts_at == datetime.fromisoformat(want["starts_at"])
    assert proposal.starts_at.utcoffset() is not None
    if "ends_at" in want:
        ends = want["ends_at"]
        assert proposal.ends_at == (datetime.fromisoformat(ends) if ends else None)
    for field in ("time_zone", "title", "place", "meeting_link", "organizer"):
        if field in want:
            assert getattr(proposal, field) == want[field]
    assert proposal.source == ("calendar_file" if "ics" in case else "mail_text")


@named([c for c in INVITES if "refuse" in c])
def test_e12_unclear_invites_are_refused_not_guessed(case: dict[str, Any]) -> None:
    proposal, reason = propose_interview(message(case))
    assert proposal is None
    assert case["refuse"].lower() in reason.lower()


def test_e12_an_invite_eml_with_a_calendar_part_is_read() -> None:
    mail = EmailMessage()
    mail["From"] = "Lee Park <lee@juniper.example>"
    mail["To"] = "ravi@example.com"
    mail["Subject"] = "Invitation: Technical interview with Juniper Transit"
    mail["Date"] = "Mon, 01 Mar 2027 09:00:00 -0600"
    mail.set_content("You are invited to a technical interview.")
    mail.add_alternative(
        "BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\n"
        "DTSTART;TZID=America/Chicago:20270316T103000\r\nDURATION:PT1H\r\n"
        "SUMMARY:Technical interview\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        subtype="calendar",
    )
    proposal, reason = propose_interview(parse_eml(mail.as_bytes()))
    assert proposal is not None, reason
    assert proposal.starts_at == datetime.fromisoformat("2027-03-16T15:30:00+00:00")
    assert proposal.time_zone == "America/Chicago"

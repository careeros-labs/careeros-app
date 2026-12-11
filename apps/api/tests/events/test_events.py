"""L2 events radar (R-417): hiring events found in the person's kept job mail (subject only) and
in the jobs they track, plus events they add; upcoming only, each with where it came from. Rules
only, nothing fetched. Fictional people, mail and jobs."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.events import radar
from careeros_api.mail import inbox
from careeros_api.mail.schemas import MailMessageListOut
from tests.conftest import World
from tests.interviews.test_rounds import applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

URL = "/api/v1/events"
TODAY = datetime.now(UTC).date()
SEEN = date(2026, 12, 1)


@pytest.mark.parametrize(
    ("text", "kind", "day", "online"),
    [
        ("Dallas Tech Career Fair on January 14, 2027", "career fair", date(2027, 1, 14), False),
        ("Join our virtual hiring event Dec 15", "hiring event", date(2026, 12, 15), True),
        ("Open house at our Austin office, 2027-02-03.", "open house", date(2027, 2, 3), False),
        ("Python meetup: Jan 5 on Zoom", "meetup", date(2027, 1, 5), True),
        ("Job fair next month", "job fair", None, False),
    ],
)
def test_l2_finds_an_event_and_its_day(
    text: str, kind: str, day: date | None, online: bool
) -> None:
    found = radar.found_in(text, SEEN)
    assert found == radar.Found(kind=kind, day=day, online=online)


@pytest.mark.parametrize(
    "text",
    [
        "Senior Data Engineer, C2C, Dallas",
        "Open to housing allowance",  # not "open house"
        "We value a fair and open process",
        "Meet up with the team on day one",  # "meet up" in a sentence is no meetup
    ],
)
def test_l2_ordinary_text_is_no_event(text: str) -> None:
    assert radar.found_in(text, SEEN) is None


def test_l2_a_day_that_next_year_lacks_is_no_day() -> None:
    # Feb 29 seen after February 2028 would roll to 2029, which has no Feb 29.
    found = radar.found_in("Career fair on Feb 29", date(2028, 3, 10))
    assert found == radar.Found(kind="career fair", day=None, online=False)


def test_l2_a_far_date_is_not_taken_from_unrelated_text() -> None:
    text = "Career fair this spring. " + "x " * 300 + "Benefits start March 1, 2027."
    assert radar.found_in(text, SEEN) == radar.Found(kind="career fair", day=None, online=False)


def test_l2_typed_events_are_listed_upcoming_only_and_can_be_removed(world: World) -> None:
    soon, past = TODAY + timedelta(days=10), TODAY - timedelta(days=1)
    with signed_in_client(fresh_email()) as client:
        made = client.post(
            URL,
            json={
                "title": "City tech job fair",
                "on": soon.isoformat(),
                "place": "Convention center",
                "url": "https://events.example.com/fair",
            },
        )
        client.post(URL, json={"title": "Old meetup", "on": past.isoformat()})
        bad = client.post(URL, json={"title": "Fair", "on": soon.isoformat(), "url": "ftp://x"})
        listed = client.get(URL).json()["items"]
        with signed_in_client(fresh_email()) as other:
            theirs = other.delete(f"{URL}/{made.json()['id']}")
            seen_by_other = other.get(URL).json()["items"]
        removed = client.delete(f"{URL}/{made.json()['id']}")
        after = client.get(URL).json()["items"]
    assert made.status_code == 201, made.text
    assert bad.status_code == 422
    assert [(e["title"], e["on"], e["place"], e["source"]) for e in listed] == [
        ("City tech job fair", soon.isoformat(), "Convention center", "typed")
    ]
    assert listed[0]["source_text"] == "You added it"
    assert (theirs.status_code, seen_by_other) == (404, [])
    assert (removed.status_code, after) == (204, [])


@pytest.mark.anyio
async def test_l2_finds_events_in_tracked_jobs_and_kept_mail(
    ingest_pool: AsyncConnectionPool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    fair = TODAY + timedelta(days=20)
    marker = await seed(
        ingest_pool, java_text=f"Meet us at our hiring event on {fair:%B} {fair.day}, {fair.year}."
    )
    mail_day = TODAY + timedelta(days=5)
    mails = [
        _mail(f"Virtual career fair {mail_day:%b} {mail_day.day}, {mail_day.year}", days_ago=1),
        _mail("Job fair: dates to follow", days_ago=3),
        _mail("Job fair long ago", days_ago=45),  # no date and over 30 days old: dropped
        _mail("Your application was received", days_ago=1),
    ]

    async def kept(*_: Any, **__: Any) -> MailMessageListOut:
        return MailMessageListOut.model_validate(
            {"items": mails, "next_cursor": None, "muted_count": 0}
        )

    monkeypatch.setattr(inbox, "messages", kept)
    with signed_in_client(fresh_email()) as client:
        applications(client, marker)
        items = client.get(URL).json()["items"]
    assert [(e["source"], e["title"], e["on"], e["online"]) for e in items] == [
        (
            "mail",
            f"Virtual career fair {mail_day:%b} {mail_day.day}, {mail_day.year}",
            mail_day.isoformat(),
            True,
        ),
        ("job", f"Hiring event: Java Developer {marker}", fair.isoformat(), False),
        ("mail", "Job fair: dates to follow", None, False),
    ]
    assert items[0]["source_text"] == "Mail from recruiting@example.com"
    assert items[1]["source_text"] == f"Job post: Java Developer {marker}"
    assert items[1]["url"] is None  # never a link CareerOS would open; the job is linked by id
    assert items[1]["job_id"]


def test_l2_one_text_the_rules_cannot_read_never_breaks_the_list(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    soon = TODAY + timedelta(days=3)
    mails = [_mail("Broken fair", days_ago=1), _mail(f"Job fair {soon:%b} {soon.day}", days_ago=1)]

    async def kept(*_: Any, **__: Any) -> MailMessageListOut:
        return MailMessageListOut.model_validate(
            {"items": mails, "next_cursor": None, "muted_count": 0}
        )

    real = radar.found_in

    def found_in(text: str, seen: date) -> radar.Found | None:
        if text == "Broken fair":
            raise ValueError("a day the rules did not expect")
        return real(text, seen)

    monkeypatch.setattr(inbox, "messages", kept)
    monkeypatch.setattr(radar, "found_in", found_in)
    with signed_in_client(fresh_email()) as client:
        answer = client.get(URL)
    assert answer.status_code == 200
    assert [e["title"] for e in answer.json()["items"]] == [f"Job fair {soon:%b} {soon.day}"]


def _mail(subject: str, days_ago: int) -> dict[str, Any]:
    return {
        "id": str(uuid7()),
        "received_at": (datetime.now(UTC) - timedelta(days=days_ago)).isoformat(),
        "direction": "received",
        "last_contact_at": (datetime.now(UTC) - timedelta(days=days_ago)).isoformat(),
        "from_address": "recruiting@example.com",
        "subject": subject,
        "category": "unknown",
        "reason": None,
        "kind": None,
        "sender_warnings": [],
        "document_mention": None,
        "application": None,
        "suggestions": [],
        "moved": None,
        "screener": {"vendor_key": None, "ask": False, "answer": None, "muted_until": None},
    }

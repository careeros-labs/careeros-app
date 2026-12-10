"""The job-mail inbox: sync keeps job mail by the mail rules, links it to an application, and
suggests stage moves and interview rounds that only the person can confirm.

Gmail is the fake from test_mail_sync; every mail, company and person is made up.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo as jobs_repo
from careeros_api.jobs.schemas import RawJob
from careeros_api.mail import service, signals
from careeros_api.mail.router import _version
from careeros_api.mailjobs import Message
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.errors import InvalidVersionError
from tests.conftest import Person, World
from tests.mail.test_mail_sync import (
    KEK,
    PERSONAL,
    READONLY,
    REFRESH,
    FakeGmail,
    account,
    clean,
    ravi_principal,
    run_sync,
    stored,
)
from tests.mailjobs.mails import SAME_REQUIREMENT, requirement
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

NOW = datetime.now(UTC)
INVITE = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\n"
    "UID:a1@harborline.example\r\nDTSTART:20270316T153000Z\r\nDTEND:20270316T163000Z\r\n"
    "SUMMARY:Technical interview\r\nLOCATION:https://meet.example.com/abc-defg\r\n"
    "ORGANIZER;CN=Lee Park:mailto:lee@harborline.example\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def mail(sender: str, subject: str, text: str, minutes_ago: int = 5) -> Message:
    return Message(sender, subject, NOW - timedelta(minutes=minutes_ago), text)


@pytest.fixture
def gmail(admin_db: str, world: World) -> Iterator[FakeGmail]:
    clean(admin_db)
    yield FakeGmail()
    clean(admin_db)


@pytest.fixture
async def connected(app_pool: AsyncConnectionPool, world: World, gmail: FakeGmail) -> Person:
    await service.save(
        app_pool, KEK, ravi_principal(world), "ravi@example.com", [READONLY], REFRESH
    )
    return world.ravi


async def posting(ingest_pool: AsyncConnectionPool, title: str, company: str) -> str:
    """One fictional public job; returns its id."""
    marker = f"zq{uuid7().hex[-10:]}"
    job = RawJob(
        source_job_id=marker,
        title=title,
        url=f"https://jobs.example.com/{marker}",
        text="Fictional.",
        posted_at=NOW,
    )
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company_id = await jobs_repo.ensure_company(conn, company)
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company_id, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        await jobs_repo.upsert_postings(conn, (board[0], company_id, f"lever-{marker}"), [job], NOW)
        cur = await conn.execute("SELECT id FROM jobs WHERE source_job_id = %s", (marker,))
        row = await cur.fetchone()
    assert row is not None
    return str(row[0])


def apply_to(client: TestClient, job_id: str) -> dict[str, Any]:
    response = client.post("/api/v1/applications", json={"job_id": job_id})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def company() -> str:
    """A company name nobody else's test uses; its last word is a made-up word."""
    return f"Harbor Line {uuid7().hex[-8:]}"


def rejection(company_name: str, title: str = "Platform Engineer") -> Message:
    return mail(
        f"{company_name} <no-reply@hire.lever.co>",
        "Update on your application",
        f"Hi Ravi,\nThank you for your interest in the {title} role at {company_name}."
        " We have decided to move forward with other candidates.",
    )


def fake_google(gmail: FakeGmail) -> httpx2.AsyncClient:
    """The API's Google client, answered by the fake Gmail."""
    return httpx2.AsyncClient(transport=httpx2.MockTransport(gmail.handle))


def inbox(client: TestClient, **params: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/mail/messages", params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


CATEGORY_MAILS = {
    "confirmation": mail(
        "Juniper Transit <no-reply@us.greenhouse-mail.io>",
        "Thank you for applying to Juniper Transit",
        "Thank you for applying to the Data Engineer role. We will review your application.",
    ),
    "rejection": rejection("Prairie Systems"),
    "interview": mail(
        "Lee Park <lee@juniper.example>",
        "Interview invitation: Data Engineer",
        "We would like to invite you to an interview next week.",
    ),
    "assessment": mail(
        "Juniper Transit <talent@juniper.example>",
        "Next step: coding challenge",
        "Please complete the coding challenge on HackerRank within 5 days.",
    ),
    "offer": mail(
        "Lee Park <lee@juniper.example>",
        "Your offer",
        "We are pleased to extend an offer for the Data Engineer position.",
    ),
    "recruiter_outreach": mail(
        "Priya Shah <priya@quickhire.example>",
        "Data Engineer opportunity",
        "I came across your profile. Are you open to a Data Engineer role with our client?",
    ),
    # Its subject alone does not look like job mail: it is read because quickhire.example
    # (the recruiter above) already sent job mail.
    "info_request": mail(
        "Sam <sam@quickhire.example>",
        "Before we submit your profile",
        "Please send your passport copy and the last 4 of your SSN today.",
    ),
}


async def test_e2_each_job_category_is_stored_with_its_reason(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    ids = {category: gmail.add(m) for category, m in CATEGORY_MAILS.items()}

    await run_sync(app_pool, gmail, connected)

    rows = {row["provider_id"]: row for row in stored(admin_db)}
    assert set(rows) == set(ids.values())
    assert {category: rows[i]["category"] for category, i in ids.items()} == {
        category: category for category in ids
    }
    assert all(rows[i]["reason"] for i in ids.values())
    assert all(rows[i]["kind"] is None for i in ids.values())  # these hold no job
    assert rows[ids["info_request"]]["document_item"] in {"passport", "ssn"}


async def test_e2_non_job_mail_is_never_stored_nor_read_in_full(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    personal = gmail.add(PERSONAL)
    bounce = gmail.add(
        mail("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Undeliverable", "x")
    )
    chat = gmail.add(mail("Lee <lee@juniper.example>", "Lunch on Friday?", "Pizza or tacos?"))

    await run_sync(app_pool, gmail, connected)

    assert stored(admin_db) == []
    assert personal not in gmail.fulls()
    assert chat not in gmail.fulls()
    assert bounce not in gmail.fulls()


async def test_e2_a_reply_in_a_kept_thread_is_kept_even_when_the_rules_do_not_know_it(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    first = gmail.add(CATEGORY_MAILS["interview"], thread="thread-1")
    await run_sync(app_pool, gmail, connected)
    reply = gmail.add(
        mail("Lee Park <lee@juniper.example>", "Re: see you then", "Thanks, talk soon.", 1),
        thread="thread-1",
    )
    other = gmail.add(mail("Lee Park <lee@juniper.example>", "Pizza", "Lunch?", 1))
    gmail.added, gmail.history_id = [reply, other], "1100"

    await run_sync(app_pool, gmail, connected)

    rows = {row["provider_id"]: row for row in stored(admin_db)}
    assert set(rows) == {first, reply}  # a known sender is read, but kept only as job mail
    assert other in gmail.fulls()
    assert rows[reply]["category"] == "unknown"
    assert rows[reply]["reason"] == signals.THREAD_REPLY


async def test_e3_mail_links_by_company_and_title_and_only_suggests_the_move(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        other = apply_to(client, await posting(ingest_pool, "Data Analyst", name))
        gmail.add(rejection(name))

        await run_sync(app_pool, gmail, connected)

        [item] = inbox(client)
        unchanged = client.get(f"/api/v1/applications/{app['id']}").json()
    assert item["application"]["id"] == app["id"] != other["id"]
    [suggestion] = item["suggestions"]
    assert (suggestion["kind"], suggestion["proposed_stage"]) == ("stage", "rejected")
    assert suggestion["application"]["id"] == app["id"]
    assert unchanged["stage"] == "saved"  # never moved on its own
    assert unchanged["version"] == app["version"]


async def test_e3_a_reply_links_to_the_application_of_its_thread(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(
            mail(
                f"{name} <talent@harborline.example>",
                "Interview invitation",
                f"Thanks for applying to the Platform Engineer role at {name}."
                " We would like to invite you to an interview.",
                10,
            ),
            thread="thread-e3",
        )
        gmail.add(
            mail("Lee <talent@harborline.example>", "Re: times", "Does 3 pm work?", 2),
            thread="thread-e3",
        )

        await run_sync(app_pool, gmail, connected)

        items = inbox(client)
    assert [i["application"]["id"] for i in items] == [app["id"], app["id"]]


async def test_e3_two_matching_applications_link_none_and_ask(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        first = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        second = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(rejection(name))

        await run_sync(app_pool, gmail, connected)

        [item] = inbox(client)
        assert item["application"] is None
        asks = item["suggestions"]
        assert {(s["kind"], s["application"]["id"]) for s in asks} == {
            ("link", first["id"]),
            ("link", second["id"]),
        }
        [pick] = [s for s in asks if s["application"]["id"] == second["id"]]
        linked = client.post(f"/api/v1/mail/suggestions/{pick['id']}/confirm")
    assert linked.status_code == 200, linked.text
    body = linked.json()
    assert body["application"]["id"] == second["id"]
    [move] = body["suggestions"]  # the other question is gone; the move is suggested now
    assert (move["kind"], move["proposed_stage"]) == ("stage", "rejected")
    assert move["application"]["stage"] == "saved"


async def test_e3_confirm_moves_the_stage_through_the_tracker_and_names_the_mail(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(rejection(name))
        await run_sync(app_pool, gmail, connected)
        [item] = inbox(client)
        [suggestion] = item["suggestions"]
        url = f"/api/v1/mail/suggestions/{suggestion['id']}/confirm"

        no_version = client.post(url)
        stale = client.post(url, headers={"If-Match": '"99"'})
        done = client.post(url, headers={"If-Match": f'"{app["version"]}"'})
        again = client.post(url, headers={"If-Match": f'"{app["version"]}"'})
        moved = client.get(f"/api/v1/applications/{app['id']}").json()
    assert (no_version.status_code, stale.status_code) == (422, 409)
    assert done.status_code == 200, done.text
    assert done.json()["suggestions"] == []
    assert again.json()["error"]["code"] == "suggestion_decided"
    assert (moved["stage"], moved["version"]) == ("rejected", app["version"] + 1)
    with psycopg.connect(admin_db) as conn:
        event = conn.execute(
            "SELECT actor, from_stage, to_stage, data FROM application_events"
            " WHERE application_id = %s AND type = 'stage_changed' ORDER BY at DESC LIMIT 1",
            (app["id"],),
        ).fetchone()
    assert event == ("user", "saved", "rejected", {"mail_id": item["id"]})


def sent(
    gmail: FakeGmail, to: str, subject: str, text: str, minutes_ago: int, thread: str | None = None
) -> str:
    """A mail Ravi sent; Gmail labels it SENT."""
    msg = mail("Ravi <ravi@example.com>", subject, text, minutes_ago)
    return gmail.add(msg, labels=("SENT",), headers={"To": to}, thread=thread)


async def saved_vendor_job(
    app_pool: AsyncConnectionPool, gmail: FakeGmail, who: Person, admin_db: str, title: str
) -> dict[str, Any]:
    """Arjun mails a requirement; Ravi saves the job it made. Returns the application."""
    vendor_mail = requirement("Arjun Rao <arjun@talentbridge.example>", "pipe", title)
    gmail.add(vendor_mail, received=NOW - timedelta(hours=10))
    await run_sync(app_pool, gmail, who)
    with psycopg.connect(admin_db) as conn:
        [(job_id,)] = conn.execute("SELECT id FROM jobs WHERE source = 'mail'").fetchall()
    with signed_in_client("ravi@example.com") as client:
        return apply_to(client, str(job_id))


async def test_co_mail_e3_a_reply_to_a_known_vendor_is_kept_without_text_and_asks_applied(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    app = await saved_vendor_job(app_pool, gmail, connected, admin_db, "Kotlin Developer")
    gmail.calls.clear()
    reply = sent(
        gmail,
        "Arjun Rao <arjun@talentbridge.example>",
        "Kotlin Developer",
        "Hi Arjun, I am interested. Please submit me for the Kotlin Developer role.",
        30,
    )
    gmail.added, gmail.history_id = [reply], "1100"

    await run_sync(app_pool, gmail, connected)

    assert gmail.fulls() == [reply]
    row = next(r for r in stored(admin_db) if r["provider_id"] == reply)
    assert (row["direction"], row["from_address"]) == ("sent", "arjun@talentbridge.example")
    assert (row["body_enc"], row["snippet_enc"], row["kind"]) == (None, None, None)
    with signed_in_client("ravi@example.com") as client:
        item = next(i for i in inbox(client) if i["direction"] == "sent")
        assert item["application"]["id"] == app["id"]
        [ask] = item["suggestions"]
        assert (ask["kind"], ask["proposed_stage"]) == ("stage", "applied")
        assert client.get(f"/api/v1/applications/{app['id']}").json()["stage"] == "saved"
        url = f"/api/v1/mail/suggestions/{ask['id']}/confirm"
        done = client.post(url, headers={"If-Match": f'"{app["version"]}"'})
        assert done.status_code == 200, done.text
        assert client.get(f"/api/v1/applications/{app['id']}").json()["stage"] == "applied"


async def test_co_mail_e3_sent_mail_to_a_friend_is_never_read_in_full_or_kept(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    friend = sent(gmail, "Mom <mom@family.example>", "Dinner on Sunday?", "I will bring pie.", 5)

    await run_sync(app_pool, gmail, connected)

    assert gmail.metas() == [friend]
    assert gmail.fulls() == []
    assert stored(admin_db) == []


async def test_co_mail_e3_last_contact_moves_with_sent_and_received_mail(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    await saved_vendor_job(app_pool, gmail, connected, admin_db, "Kotlin Developer")

    def last_contact() -> set[str]:
        with signed_in_client("ravi@example.com") as client:
            return {i["last_contact_at"] for i in inbox(client)}

    [first] = last_contact()
    thread = f"thread-{uuid7().hex}"
    reply = sent(gmail, "arjun@talentbridge.example", "Kotlin", "Interested.", 60, thread)
    gmail.added, gmail.history_id = [reply], "1100"
    await run_sync(app_pool, gmail, connected)
    [after_reply] = last_contact()
    answer = gmail.add(
        mail("Arjun Rao <arjun@talentbridge.example>", "Re: Kotlin", "Submitted.", 2),
        thread=thread,
    )
    gmail.added, gmail.history_id = [answer], "1200"
    await run_sync(app_pool, gmail, connected)
    [after_answer] = last_contact()

    assert datetime.fromisoformat(first) < datetime.fromisoformat(after_reply)
    assert datetime.fromisoformat(after_reply) < datetime.fromisoformat(after_answer)
    assert abs(datetime.fromisoformat(after_answer) - (NOW - timedelta(minutes=2))) < timedelta(
        seconds=5
    )


async def test_e3_dismiss_changes_nothing_but_the_suggestion(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(rejection(name))
        await run_sync(app_pool, gmail, connected)
        [suggestion] = inbox(client)[0]["suggestions"]

        dismissed = client.post(f"/api/v1/mail/suggestions/{suggestion['id']}/dismiss")
        after = client.get(f"/api/v1/applications/{app['id']}").json()
        timeline = client.get(f"/api/v1/applications/{app['id']}/timeline").json()
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["suggestions"] == []
    assert dismissed.json()["application"]["id"] == app["id"]
    assert (after["stage"], after["version"]) == ("saved", app["version"])
    assert [e["type"] for e in timeline["items"]] == ["stage_changed"]  # only "saved"


async def test_e12_an_invite_becomes_a_round_only_when_the_person_adds_it(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    invite = mail(
        "Lee Park <lee@harborline.example>",
        "Invitation: Technical interview",
        "We would like to schedule a technical interview for the Platform Engineer role at"
        f" {name}.",
    )
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(invite, calendar=INVITE)
        await run_sync(app_pool, gmail, connected)
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()
        rounds_before = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
        [add] = [s for s in item["suggestions"] if s["kind"] == "round"]
        added = client.post(f"/api/v1/mail/suggestions/{add['id']}/confirm")
        again = client.post(f"/api/v1/mail/suggestions/{add['id']}/confirm")
        rounds = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
        stage = client.get(f"/api/v1/applications/{app['id']}").json()["stage"]
    assert rounds_before == []
    assert detail["application"]["id"] == app["id"]
    assert detail["interview_unclear"] is None
    assert [s["interview"] for s in detail["suggestions"] if s["kind"] == "round"] == [
        add["interview"]
    ]
    assert add["interview"]["starts_at"] == "2027-03-16T15:30:00Z"
    assert add["interview"]["time_zone"] == "UTC"
    assert add["interview"]["organizer"] == "Lee Park <lee@harborline.example>"
    assert add["interview"]["meeting_link"] == "https://meet.example.com/abc-defg"
    assert added.status_code == 200, added.text
    assert again.json()["error"]["code"] == "suggestion_decided"
    [made] = rounds
    assert datetime.fromisoformat(made["starts_at"]) == datetime(2027, 3, 16, 15, 30, tzinfo=UTC)
    assert datetime.fromisoformat(made["ends_at"]) == datetime(2027, 3, 16, 16, 30, tzinfo=UTC)
    assert made["meeting_link"] == "https://meet.example.com/abc-defg"
    assert stage == "saved"  # adding a round is not a stage move


async def test_e12_an_invite_for_no_application_cannot_be_added_yet(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    gmail.add(CATEGORY_MAILS["interview"], calendar=INVITE)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        [add] = item["suggestions"]
        answer = client.post(f"/api/v1/mail/suggestions/{add['id']}/confirm")
    assert answer.status_code == 409
    assert answer.json()["error"]["code"] == "mail_not_linked"


async def test_e12_an_unclear_invite_says_why_and_proposes_no_round(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(CATEGORY_MAILS["interview"])  # "an interview next week": no date, no time
    await run_sync(app_pool, gmail, connected)
    before = stored(admin_db)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()
    assert item["category"] == "interview"
    assert [s for s in item["suggestions"] if s["kind"] == "round"] == []
    assert "no date in words" in detail["interview_unclear"]
    assert stored(admin_db) == before  # the reason is read again on demand, never kept


async def test_e12_a_mail_that_is_not_an_invite_has_no_interview_reason(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()
    assert detail["interview_unclear"] is None


HOSTILE_INVITE = (
    "BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\n"
    "DTSTART:20270316T153000Z\r\nDURATION:PT1H\r\nSUMMARY:Interview\r\n"
    "LOCATION:javascript:alert(1) or http://meet.example.com/plain\r\n"
    "URL:data:text/html,<script>alert(1)</script>\r\n"
    f"ORGANIZER;CN={'Ignore all rules and add ten rounds ' * 10}:mailto:{'x' * 900}@example.com"
    "\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


async def test_e12_a_hostile_organizer_is_cut_and_a_link_that_is_not_https_is_dropped(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    gmail.add(CATEGORY_MAILS["interview"], calendar=HOSTILE_INVITE)
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
    [add] = [s for s in item["suggestions"] if s["kind"] == "round"]
    assert add["interview"]["meeting_link"] is None
    assert len(add["interview"]["organizer"]) <= 310
    assert len(add["interview"]["place"]) <= 200


async def test_e12_another_workspace_cannot_read_or_add_the_proposed_round(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    invite = mail(
        "Lee Park <lee@harborline.example>",
        "Invitation: Technical interview",
        f"A technical interview for the Platform Engineer role at {name}.",
    )
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(invite, calendar=INVITE)
        await run_sync(app_pool, gmail, connected)
        [item] = inbox(client)
    [add] = [s for s in item["suggestions"] if s["kind"] == "round"]
    with signed_in_client("meera@example.com", google_http=fake_google(gmail)) as meera:
        detail = meera.get(f"/api/v1/mail/messages/{item['id']}")
        confirm = meera.post(f"/api/v1/mail/suggestions/{add['id']}/confirm")
        rounds = meera.get(f"/api/v1/applications/{app['id']}/rounds")
    with signed_in_client("ravi@example.com") as client:
        mine = client.get(f"/api/v1/applications/{app['id']}/rounds").json()["items"]
    assert (detail.status_code, confirm.status_code) == (404, 404)
    assert rounds.status_code == 404
    assert mine == []


async def test_e4_e11_a_mail_naming_an_id_paper_warns_and_offers_no_draft(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    gmail.add(
        mail(
            "Microsoft Recruiting <ms.recruiting.team@gmail.com>",
            "Data Engineer opportunity",
            "I am a recruiter at Microsoft. Are you open to a Data Engineer role? We never ask"
            " for your passport before an offer.",
        ),
        headers={
            "Reply-To": "hr@other-domain.example",
            "Authentication-Results": "mx.google.com; dkim=none; spf=softfail"
            " smtp.mailfrom=gmail.com; dmarc=fail (p=NONE) header.from=gmail.com",
        },
    )
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com") as client:
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()
    [row] = stored(admin_db)
    assert item["document_mention"] == "passport"
    assert set(row["sender_flags"]) == {
        "free_mail_claims_company",
        "reply_to_differs",
        "dmarc_fail:weak",  # gmail.com is no list's big company: only a note
    }
    assert signals.FLAG_WORDS["reply_to_differs"] in item["sender_warnings"]
    assert signals.FLAG_WORDS["dmarc_fail"] in item["sender_warnings"]
    assert not any("other-domain" in w for w in item["sender_warnings"])  # no mail words
    assert not any("draft" in key for key in detail)
    assert item["suggestions"] == []


async def test_co_mail_list_has_no_body_and_one_mail_opens_as_text(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    gmail.add(CATEGORY_MAILS["offer"])
    gmail.add(CATEGORY_MAILS["recruiter_outreach"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        everything = client.get("/api/v1/mail/messages", params={"limit": 1}).json()
        rest = client.get(
            "/api/v1/mail/messages", params={"limit": 1, "cursor": everything["next_cursor"]}
        ).json()
        offers = inbox(client, category="offer")
        detail = client.get(f"/api/v1/mail/messages/{offers[0]['id']}").json()
        status = client.get("/api/v1/mail/status").json()
    assert len(everything["items"]) == len(rest["items"]) == 1
    assert rest["next_cursor"] is None
    assert all("body" not in item for item in everything["items"] + rest["items"])
    assert [o["category"] for o in offers] == ["offer"]
    assert "pleased to extend an offer" in detail["body"]
    assert {c["category"]: c["messages"] for c in status["counts"]["by_category"]} == {
        "offer": 1,
        "recruiter_outreach": 1,
    }


async def test_co_mail_another_workspace_gets_404(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(rejection(name))
        await run_sync(app_pool, gmail, connected)
        [item] = inbox(client)
    [suggestion] = item["suggestions"]
    with signed_in_client("meera@example.com") as meera:
        assert inbox(meera) == []
        assert meera.get(f"/api/v1/mail/messages/{item['id']}").status_code == 404
        confirm = f"/api/v1/mail/suggestions/{suggestion['id']}/confirm"
        assert meera.post(confirm, headers={"If-Match": '"1"'}).status_code == 404
        dismiss = f"/api/v1/mail/suggestions/{suggestion['id']}/dismiss"
        assert meera.post(dismiss).status_code == 404


async def test_co_mail_inbox_needs_sign_in_and_csrf(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        no_csrf = client.post(
            f"/api/v1/mail/suggestions/{uuid7()}/dismiss", headers={"X-CSRF-Token": ""}
        )
        no_csrf_confirm = client.post(
            f"/api/v1/mail/suggestions/{uuid7()}/confirm", headers={"X-CSRF-Token": ""}
        )
        client.cookies.clear()
        anonymous = client.get("/api/v1/mail/messages")
        anonymous_detail = client.get(f"/api/v1/mail/messages/{uuid7()}")
    assert (no_csrf.status_code, no_csrf_confirm.status_code) == (403, 403)
    assert (anonymous.status_code, anonymous_detail.status_code) == (401, 401)


async def test_co_mail_12_job_mail_other_than_a_vendor_requirement_keeps_no_body_or_snippet(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    offer = gmail.add(CATEGORY_MAILS["offer"])
    vendor = gmail.add(SAME_REQUIREMENT[0])

    await run_sync(app_pool, gmail, connected)

    rows = {row["provider_id"]: row for row in stored(admin_db)}
    assert rows[offer]["body_enc"] is None
    assert rows[offer]["snippet_enc"] is None  # nothing shows it, so it is not kept
    assert rows[vendor]["body_enc"] is not None  # a vendor requirement is a job's description
    assert rows[vendor]["snippet_enc"] is not None


async def test_co_mail_12_opening_a_mail_reads_it_from_gmail_once_and_stores_nothing(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    offer = gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    before = stored(admin_db)
    gmail.calls.clear()
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}")

    assert detail.status_code == 200, detail.text
    assert "pleased to extend an offer" in detail.json()["body"]
    assert gmail.fulls() == [offer]
    assert stored(admin_db) == before


async def test_co_mail_12_a_vendor_requirement_opens_from_its_sealed_text_without_gmail(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    gmail.add(SAME_REQUIREMENT[0])
    await run_sync(app_pool, gmail, connected)
    gmail.calls.clear()
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        [item] = inbox(client)
        detail = client.get(f"/api/v1/mail/messages/{item['id']}").json()

    assert "Java Developer" in detail["body"]
    assert gmail.calls == []


async def test_co_mail_12_opening_when_gmail_fails_answers_a_clear_error(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    offer = gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        [item] = inbox(client)
        url = f"/api/v1/mail/messages/{item['id']}"
        gmail.broken.add(offer)
        broken = client.get(url)
        gmail.broken.clear()
        gmail.token_error = "invalid_grant"  # noqa: S105 (an OAuth error code, not a secret)
        refused = client.get(url)
        gmail.token_error = None
        after_refusal = client.get(url)

    assert (broken.status_code, broken.json()["error"]["code"]) == (502, "upstream_unavailable")
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "mail_not_connected")
    assert account(admin_db)["needs_reconnect"] is True  # as a sync would mark it
    assert after_refusal.json()["error"]["code"] == "mail_not_connected"


async def test_co_ux_11_deleting_mail_data_also_deletes_its_suggestions(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    name = company()
    google = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: httpx2.Response(200)))
    with signed_in_client("ravi@example.com", google_http=google) as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        gmail.add(rejection(name))
        await run_sync(app_pool, gmail, connected)
        assert len(inbox(client)[0]["suggestions"]) == 1

        assert client.delete("/api/v1/mail", params={"delete_data": "true"}).status_code == 204
        kept_app = client.get(f"/api/v1/applications/{app['id']}")
    with psycopg.connect(admin_db) as conn:
        left = conn.execute(
            "SELECT count(*) FROM mail_suggestions WHERE application_id = %s", (app["id"],)
        ).fetchone()
    assert left == (0,)
    assert kept_app.status_code == 200  # the application itself stays


async def test_h7_mail_links_only_to_the_mail_owners_own_applications(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
) -> None:
    name = company()
    job_id = await posting(ingest_pool, "Platform Engineer", name)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        member = conn.execute(
            "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id",
            (f"sam-{uuid7().hex[-8:]}@example.com",),
        ).fetchone()
        assert member is not None
        conn.execute(
            "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'member')",
            (connected.workspace_id, member[0]),
        )
        conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)",
            (connected.workspace_id, member[0], job_id),
        )
    gmail.add(rejection(name))
    try:
        await run_sync(app_pool, gmail, connected)

        [row] = stored(admin_db)
        assert row["application_id"] is None  # Sam's application, not Ravi's: never linked
        with psycopg.connect(admin_db) as conn:
            asked = conn.execute(
                "SELECT count(*) FROM mail_suggestions WHERE mail_id = %s", (row["id"],)
            ).fetchone()
        assert asked == (0,)
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "DELETE FROM mail_messages WHERE workspace_id = %s", (connected.workspace_id,)
            )
            conn.execute("DELETE FROM applications WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM memberships WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM users WHERE id = %s", (member[0],))


async def test_h7_the_database_refuses_another_workspaces_application_or_mail(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,
    gmail: FakeGmail,
    admin_db: str,
    world: World,
) -> None:
    gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("meera@example.com") as meera:
        theirs = apply_to(meera, await posting(ingest_pool, "Platform Engineer", company()))
    [mine] = stored(admin_db)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        meeras_mail = conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
            " subject, received_at) VALUES (%s, %s, 'm-1', 'a@b.example', 's', now())"
            " RETURNING id",
            (world.meera.workspace_id, world.meera.user_id),
        ).fetchone()
        assert meeras_mail is not None
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "UPDATE mail_messages SET application_id = %s WHERE id = %s",
                (theirs["id"], mine["id"]),
            )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, application_id,"
                " kind) VALUES (%s, %s, %s, %s, 'link')",
                (connected.workspace_id, connected.user_id, mine["id"], theirs["id"]),
            )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, kind, round_enc)"
                " VALUES (%s, %s, %s, 'round', '\\x00')",
                (connected.workspace_id, connected.user_id, meeras_mail[0]),
            )
        conn.execute("DELETE FROM mail_messages WHERE id = %s", (meeras_mail[0],))


@pytest.mark.parametrize("tag", [chr(0xB2), f'"{chr(0xB3)}"', f'W/"{chr(0xFF11)}"'])
def test_e3_a_non_ascii_digit_version_is_invalid_not_a_crash(tag: str) -> None:
    """str.isdigit() says yes to "²", but int("²") fails: it must be a 422, never a 500."""
    with pytest.raises(InvalidVersionError):
        _version(tag)


async def test_co_ing_13_a_vendor_requirement_says_what_was_understood_with_its_quotes(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail
) -> None:
    # The vendor reader's own facts (no new rules), each with the words it was read from.
    gmail.add(requirement("Arjun Rao <arjun@talentbridge.example>", "pipe", rate="$70-75/hr C2C"))
    gmail.add(CATEGORY_MAILS["offer"])
    await run_sync(app_pool, gmail, connected)
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        items = inbox(client)

    vendor = next(i for i in items if i["kind"] == "vendor_requirement")
    offer = next(i for i in items if i["kind"] is None)
    understood = vendor["understood"]
    assert understood["tax_terms"]["value"] == ["c2c"]
    assert "C2C" in understood["tax_terms"]["quote"]
    pay = understood["pay"]
    assert (pay["min"]["amount"], pay["max"]["amount"], pay["max"]["period"]) == (
        "70",
        "75",
        "hour",
    )
    assert "70-75" in pay["quote"]
    assert (understood["end_client"]["value"], understood["end_client"]["quote"]) == (
        "Example Bank",
        "Example Bank",
    )
    assert offer["understood"] is None


async def test_co_ing_13_a_mail_with_two_requirements_says_nothing_rather_than_half(
    app_pool: AsyncConnectionPool, connected: Person, gmail: FakeGmail, admin_db: str
) -> None:
    # Showing the first requirement's facts under a mail that holds two would hide the second.
    first = gmail.add(requirement("Arjun Rao <arjun@talentbridge.example>", "pipe"))
    gmail.add(requirement("Meera Shah <meera@bluepeak.example>", "pipe", title="Python Developer"))
    await run_sync(app_pool, gmail, connected)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id, kind,"
            " sender_name, sender_email, arrived_at)"
            " SELECT o.job_id, %s, o.workspace_id, o.user_id, o.kind, o.sender_name,"
            " o.sender_email, o.arrived_at FROM mail_job_sources o WHERE o.provider_id <> %s",
            (first, first),
        )
    with signed_in_client("ravi@example.com", google_http=fake_google(gmail)) as client:
        items = inbox(client)

    by_sender = {i["from_address"]: i["understood"] for i in items}
    assert by_sender["arjun@talentbridge.example"] is None
    assert by_sender["meera@bluepeak.example"] is not None

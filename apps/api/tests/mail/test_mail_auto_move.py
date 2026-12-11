"""Moving stages by mail when the person turned it on: only a sure, forward move from a mail
already linked through its thread, from a sender with no warnings; each move has a reason on the
timeline and an Undo. Everything else stays a suggestion, and a rejection also until the person
confirmed 10 rejection suggestions since they last undid one. Every mail, company and person is
made up.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.mail import service, signals
from careeros_api.mail.signals import SURE_MOVES
from careeros_api.mailjobs import Message
from tests.conftest import Person, World
from tests.mail.test_mail_inbox import (
    apply_to,
    company,
    connected,  # noqa: F401 (fixture)
    gmail,  # noqa: F401 (fixture)
    inbox,
    mail,
    posting,
    rejection,
)
from tests.mail.test_mail_sync import KEK, READONLY, REFRESH, FakeGmail, run_sync
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

LEVER = "no-reply@hire.lever.co"

# These tests cover how a sure move happens; whether a category has enough proof to move at all
# is the gate's job (tests/mailrules/test_accuracy.py), so here every sure category has it.
PROVEN: dict[str, Any] = {
    "mails": 400,
    "categories": {
        c: {"mails": 100, "caught": 100, "called": 100, "unsure": 0} for c in SURE_MOVES
    },
}


@pytest.fixture(autouse=True)
def proven(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signals, "ACCURACY", PROVEN)


@pytest.fixture
def auto_off_after(admin_db: str, world: World) -> Iterator[None]:
    """The setting lives on the person, who outlives one test: always back to off."""
    yield
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE users SET settings = settings - 'mail_auto_move' WHERE id = ANY(%s)",
            ([world.ravi.user_id, world.meera.user_id],),
        )


def turn_on(client: TestClient) -> None:
    answer = client.patch("/api/v1/mail", json={"auto_move": True})
    assert answer.status_code == 200, answer.text
    assert answer.json()["auto_move"] is True


def confirmed_rejections(
    admin_db: str, who: Person, application_id: str, count: int, status: str = "confirmed"
) -> None:
    """Rejection suggestions the person already said yes (or no) to, on mail of a month ago."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for _ in range(count):
            row = conn.execute(
                "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address,"
                " subject, received_at) VALUES (%s, %s, %s, %s, 'Update on your application',"
                " now() - interval '30 days') RETURNING id",
                (who.workspace_id, who.user_id, f"seen-{uuid7().hex}", LEVER),
            ).fetchone()
            assert row is not None
            conn.execute(
                "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, application_id,"
                " kind, proposed_stage, status, decided_at)"
                " VALUES (%s, %s, %s, %s, 'stage', 'rejected', %s, now())",
                (who.workspace_id, who.user_id, row[0], application_id, status),
            )


def to_confirm(client: TestClient) -> int:
    status = client.get("/api/v1/mail/status").json()
    assert status["rejections_warmup_total"] == 10
    count: int = status["rejections_to_confirm"]
    return count


def thread(fake: FakeGmail, name: str, then: Message, thread_id: str, **kw: Any) -> None:
    """A receipt that links by company and title, then a later mail in the same thread."""
    fake.add(
        mail(
            f"{name} <{LEVER}>",
            f"Thank you for applying to {name}",
            f"Thank you for applying to the Platform Engineer role at {name}."
            " We will review your application.",
            10,
        ),
        thread=thread_id,
    )
    fake.add(then, thread=thread_id, **kw)


def stage(client: TestClient, app: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/api/v1/applications/{app['id']}").json()
    return body


def move(client: TestClient, app: dict[str, Any], to: str) -> dict[str, Any]:
    answer = client.patch(
        f"/api/v1/applications/{app['id']}",
        json={"stage": to},
        headers={"If-Match": f'"{app["version"]}"'},
    )
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def last_event(admin_db: str, app: dict[str, Any]) -> tuple[Any, ...] | None:
    with psycopg.connect(admin_db) as conn:
        return conn.execute(
            "SELECT actor, from_stage, to_stage, data->>'category' FROM application_events"
            " WHERE application_id = %s AND type = 'stage_changed' ORDER BY at DESC, id DESC"
            " LIMIT 1",
            (app["id"],),
        ).fetchone()


async def test_co_trk_07_off_by_default_a_linked_rejection_is_only_suggested(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/mail/status").json()["auto_move"] is False
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        thread(gmail, name, rejection(name), "t-off")

        await run_sync(app_pool, gmail, connected)

        later = inbox(client)[0]
        after = stage(client, app)
    assert after["stage"] == "saved"
    assert later["moved"] is None
    assert [s["proposed_stage"] for s in later["suggestions"]] == ["rejected"]


async def test_co_trk_07_on_a_linked_rejection_moves_with_a_system_event_and_reason(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-on")

        await run_sync(app_pool, gmail, connected)

        later = inbox(client)[0]
        after = stage(client, app)
        timeline = client.get(f"/api/v1/applications/{app['id']}/timeline").json()["items"]
    assert after["stage"] == "rejected"
    assert last_event(admin_db, app) == ("system", "saved", "rejected", "rejection")
    assert later["suggestions"] == []
    assert later["moved"]["from_stage"] == "saved"
    assert later["moved"]["to_stage"] == "rejected"
    [moved] = [e for e in timeline if e["actor"] == "system"]
    assert moved["reason"].startswith(f"Moved by mail from {LEVER} on ")
    assert moved["reason"].endswith(": rejection")


async def test_co_trk_02_on_a_receipt_in_a_linked_thread_moves_saved_to_applied(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        receipt = mail(f"{name} <{LEVER}>", "Re: your application", "Thank you for applying.", 2)
        thread(gmail, name, receipt, "t-receipt")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "applied"
    with psycopg.connect(admin_db) as conn:
        copies = conn.execute(
            "SELECT count(*) FROM application_receipts WHERE application_id = %s"
            " AND kind = 'posting' AND automatic",
            (app["id"],),
        ).fetchone()
        applied = conn.execute(
            "SELECT count(*) FROM action_events WHERE application_id = %s AND type = 'app.applied'",
            (app["id"],),
        ).fetchone()
    assert (copies, applied) == ((1,), (1,))  # as a move to applied by hand


VENDOR = "Priya Nair <priya@brightstaffing.example>"


def vendor_thread(fake: FakeGmail, name: str, thread_id: str, **kw: Any) -> None:
    """A staffing vendor's outreach naming the role and client, then, in the same thread, the
    vendor saying it sent the profile on: sorted a receipt, but the truer stage is
    submitted_by_vendor."""
    fake.add(
        mail(
            VENDOR,
            f"Platform Engineer at {name}",
            f"Hi Ravi, I came across your profile for a Platform Engineer role at my client {name}."
            " Are you open to it?",
            10,
        ),
        thread=thread_id,
    )
    fake.add(
        mail(
            VENDOR,
            f"Re: Platform Engineer at {name}",
            f"Hi Ravi, I have submitted your profile to the client ({name}) at $68/hr C2C."
            " I will update you once I hear back.",
            2,
        ),
        thread=thread_id,
        **kw,
    )


async def test_co_trk_02_on_a_vendor_submission_in_a_linked_thread_moves_to_submitted_by_vendor(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        vendor_thread(gmail, name, "t-vendor")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "submitted_by_vendor"
    assert last_event(admin_db, app) == ("system", "saved", "submitted_by_vendor", "confirmation")
    with psycopg.connect(admin_db) as conn:
        applied = conn.execute(
            "SELECT count(*) FROM action_events WHERE application_id = %s AND type = 'app.applied'",
            (app["id"],),
        ).fetchone()
    assert applied == (0,)  # as a move to submitted_by_vendor by hand


# What Gmail's check can say about the vendor's own mail (brightstaffing.example, a domain no list
# knows). A weak flag alone still holds the move: a stage moves by itself only for a clean sender.
SENDER_TO_CHECK: dict[str, dict[str, Any]] = {
    "weak: spf softfail": {
        "headers": {
            "Authentication-Results": "mx.google.com; spf=softfail"
            " smtp.mailfrom=brightstaffing.example; dkim=none; dmarc=none"
            " header.from=brightstaffing.example"
        }
    },
    "weak: no Gmail check": {"gmail_check": False},
    "strong: answers go elsewhere": {"headers": {"Reply-To": "priya@other-agency.example"}},
}


@pytest.mark.parametrize("auth", list(SENDER_TO_CHECK))
async def test_co_trk_02_a_sender_to_check_never_moves_a_stage_on_its_own(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
    auth: str,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        vendor_thread(gmail, name, f"t-check-{uuid7().hex[-6:]}", **SENDER_TO_CHECK[auth])

        await run_sync(app_pool, gmail, connected)

        asked = [s["proposed_stage"] for m in inbox(client) for s in m["suggestions"]]
        assert stage(client, app)["stage"] == "saved"
    assert asked == ["submitted_by_vendor"]


async def test_co_trk_02_off_a_vendor_submission_suggests_submitted_by_vendor(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        vendor_thread(gmail, name, "t-vendor-off")

        await run_sync(app_pool, gmail, connected)

        asked = [s["proposed_stage"] for m in inbox(client) for s in m["suggestions"]]
        assert stage(client, app)["stage"] == "saved"
    assert asked == ["submitted_by_vendor"]


async def test_co_trk_02_a_vendor_submission_never_moves_or_asks_backwards(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = move(
            client,
            apply_to(client, await posting(ingest_pool, "Platform Engineer", name)),
            "screening",
        )
        vendor_thread(gmail, name, "t-vendor-back")

        await run_sync(app_pool, gmail, connected)

        asked = [s["proposed_stage"] for m in inbox(client) for s in m["suggestions"]]
        assert stage(client, app)["stage"] == "screening"
    assert asked == []


async def test_co_trk_07_an_open_interview_suggestion_stops_a_rejection_moving_on_its_own(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        # The invite starts the thread and links by words only, so its move is asked.
        gmail.add(
            mail(
                f"{name} <{LEVER}>",
                "Interview invitation",
                f"Thanks for applying to the Platform Engineer role at {name}."
                " We would like to invite you to an interview.",
                10,
            ),
            thread="t-asked",
        )
        gmail.add(rejection(name), thread="t-asked")

        await run_sync(app_pool, gmail, connected)

        asked = sorted(s["proposed_stage"] for m in inbox(client) for s in m["suggestions"])
        assert stage(client, app)["stage"] == "saved"
    assert asked == ["interview", "rejected"]


async def test_co_trk_07_never_backwards_and_a_rejection_after_an_interview_asks(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    name, other = company(), company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        offer = move(
            client, apply_to(client, await posting(ingest_pool, "Platform Engineer", name)), "offer"
        )
        talks = move(
            client,
            apply_to(client, await posting(ingest_pool, "Platform Engineer", other)),
            "interview",
        )
        invite = mail(
            f"{name} <{LEVER}>",
            "Interview invitation",
            "We would like to invite you to an interview.",
            2,
        )
        thread(gmail, name, invite, "t-back")
        thread(gmail, other, rejection(other), "t-conflict")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, offer)["stage"] == "offer"
        assert stage(client, talks)["stage"] == "interview"
        asked = {s["proposed_stage"] for m in inbox(client) for s in m["suggestions"]}
    assert asked == {"interview", "rejected"}


async def test_co_trk_07_a_closed_application_never_moves(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = move(
            client,
            apply_to(client, await posting(ingest_pool, "Platform Engineer", name)),
            "withdrawn",
        )
        thread(
            gmail,
            name,
            mail(f"{name} <{LEVER}>", "Your offer", "We are pleased to extend an offer.", 2),
            "t-closed",
        )

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "withdrawn"


async def test_co_trk_07_a_mail_matched_only_by_words_or_twice_is_only_suggested(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    one, two = company(), company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        single = apply_to(client, await posting(ingest_pool, "Platform Engineer", one))
        first = apply_to(client, await posting(ingest_pool, "Platform Engineer", two))
        second = apply_to(client, await posting(ingest_pool, "Platform Engineer", two))
        gmail.add(rejection(one))  # a new thread: linked by the matcher's words only
        gmail.add(rejection(two))  # two applications match: none is linked

        await run_sync(app_pool, gmail, connected)

        stages = {stage(client, a)["stage"] for a in (single, first, second)}
        kinds = sorted(s["kind"] for m in inbox(client) for s in m["suggestions"])
    assert stages == {"saved"}
    assert kinds == ["link", "link", "stage"]


async def test_co_trk_07_a_sender_with_warnings_is_only_suggested(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        thread(
            # A hiring system's mail whose answers go to a free mail address.
            gmail,
            name,
            rejection(name),
            "t-flag",
            headers={"Reply-To": "harbor.hr@gmail.com"},
        )

        await run_sync(app_pool, gmail, connected)

        later = inbox(client)[0]
        assert stage(client, app)["stage"] == "saved"
    assert later["sender_warnings"]
    assert [s["proposed_stage"] for s in later["suggestions"]] == ["rejected"]


async def test_co_ux_07_undo_restores_the_stage_and_the_mail_suggests_nothing_more(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-undo")
        await run_sync(app_pool, gmail, connected)
        later = inbox(client)[0]
        url = f"/api/v1/mail/moves/{later['moved']['event_id']}/undo"
        version = stage(client, app)["version"]

        no_version = client.post(url)
        stale = client.post(url, headers={"If-Match": f'"{version - 1}"'})
        done = client.post(url, headers={"If-Match": f'"{version}"'})
        again = client.post(url, headers={"If-Match": f'"{version + 1}"'})
        after = stage(client, app)
    assert (no_version.status_code, stale.status_code) == (422, 409)
    assert done.status_code == 200, done.text
    assert done.json()["moved"] is None
    assert done.json()["suggestions"] == []  # undone means "no": it is not asked again
    assert again.status_code == 404
    assert (after["stage"], after["version"]) == ("saved", version + 1)
    assert last_event(admin_db, app) == ("user", "rejected", "saved", None)


async def test_co_trk_07_another_persons_mail_never_moves_my_application_nor_undoes_it(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    world: World,
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("meera@example.com") as meera:
        turn_on(meera)
    await service.save(
        app_pool,
        KEK,
        Principal(world.meera.user_id, world.meera.workspace_id, b""),
        "meera@example.com",
        [READONLY],
        REFRESH,
    )
    with signed_in_client("ravi@example.com") as client:
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-meera")

        await run_sync(app_pool, gmail, world.meera)  # Meera's mailbox holds the thread

        assert stage(client, app)["stage"] == "saved"
        turn_on(client)
        await run_sync(app_pool, gmail, connected)  # Ravi's own copy of it does move his
        later = inbox(client)[0]
        version = stage(client, app)["version"]
    with signed_in_client("meera@example.com") as meera:
        undo = meera.post(
            f"/api/v1/mail/moves/{later['moved']['event_id']}/undo",
            headers={"If-Match": f'"{version}"'},
        )
    with signed_in_client("ravi@example.com") as client:
        assert stage(client, app)["stage"] == "rejected"
    assert undo.status_code == 404


async def test_co_mail_04_nine_confirmed_rejections_keep_a_rejection_a_suggestion(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        assert to_confirm(client) == 10
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 9)
        thread(gmail, name, rejection(name), "t-nine")

        await run_sync(app_pool, gmail, connected)

        later = inbox(client)[0]
        assert stage(client, app)["stage"] == "saved"
        assert later["moved"] is None
        [asked] = later["suggestions"]
        assert asked["proposed_stage"] == "rejected"
        assert to_confirm(client) == 1
        version = stage(client, app)["version"]
        yes = client.post(
            f"/api/v1/mail/suggestions/{asked['id']}/confirm",
            headers={"If-Match": f'"{version}"'},
        )
        assert yes.status_code == 200, yes.text
        assert to_confirm(client) == 0  # the tenth "yes" in the Inbox ends the warm-up


async def test_co_mail_04_ten_confirmed_rejections_let_a_rejection_move(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-ten")

        await run_sync(app_pool, gmail, connected)

        assert to_confirm(client) == 0
        assert stage(client, app)["stage"] == "rejected"
        assert inbox(client)[0]["suggestions"] == []


async def test_co_mail_15_without_proof_on_the_blind_set_a_rejection_only_asks(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    low = {"mails": 22, "caught": 13, "called": 13, "unsure": 2}  # 0.772: under 0.90
    unproven = {"mails": 220, "categories": PROVEN["categories"] | {"rejection": low}}
    monkeypatch.setattr(signals, "ACCURACY", unproven)
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        thread(gmail, name, rejection(name), "t-unproven")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "saved"
        assert [s["proposed_stage"] for s in inbox(client)[0]["suggestions"]] == ["rejected"]


async def test_co_mail_04_a_workspace_members_confirmations_never_count(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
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
        sams = conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)"
            " RETURNING id",
            (connected.workspace_id, member[0], await posting(ingest_pool, "Data Engineer", name)),
        ).fetchone()
        assert sams is not None
    sam = Person(user_id=member[0], workspace_id=connected.workspace_id)
    try:
        confirmed_rejections(admin_db, sam, sams[0], 10)  # Sam's, in Ravi's own workspace
        with signed_in_client("ravi@example.com") as client:
            turn_on(client)
            app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
            thread(gmail, name, rejection(name), "t-sam")

            await run_sync(app_pool, gmail, connected)

            assert to_confirm(client) == 10
            assert stage(client, app)["stage"] == "saved"
    finally:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("DELETE FROM mail_messages WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM applications WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM memberships WHERE user_id = %s", (member[0],))
            conn.execute("DELETE FROM users WHERE id = %s", (member[0],))


async def test_co_mail_04_undoing_an_automatic_rejection_starts_the_count_again(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 12)
        thread(gmail, name, rejection(name), "t-undone")
        await run_sync(app_pool, gmail, connected)
        moved = inbox(client)[0]["moved"]
        undo = client.post(
            f"/api/v1/mail/moves/{moved['event_id']}/undo",
            headers={"If-Match": f'"{stage(client, app)["version"]}"'},
        )
        assert undo.status_code == 200, undo.text

        assert to_confirm(client) == 10  # only confirmations after the undo count
        confirmed_rejections(admin_db, connected, app["id"], 9)
        assert to_confirm(client) == 1
        confirmed_rejections(admin_db, connected, app["id"], 1)
        assert to_confirm(client) == 0


async def test_co_mail_04_receipts_interviews_and_offers_need_no_warm_up(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    auto_off_after: None,
) -> None:
    names = [company(), company(), company()]
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        apps = [apply_to(client, await posting(ingest_pool, "Platform Engineer", n)) for n in names]
        receipt, invite, offer = (
            mail(f"{names[0]} <{LEVER}>", "Re: your application", "Thank you for applying.", 2),
            mail(
                f"{names[1]} <{LEVER}>",
                "Interview invitation",
                "We would like to invite you to an interview.",
                2,
            ),
            mail(f"{names[2]} <{LEVER}>", "Your offer", "We are pleased to extend an offer.", 2),
        )
        for i, (n, then) in enumerate(zip(names, (receipt, invite, offer), strict=True)):
            thread(gmail, n, then, f"t-open-{i}")

        await run_sync(app_pool, gmail, connected)

        assert to_confirm(client) == 10
        assert [stage(client, a)["stage"] for a in apps] == ["applied", "interview", "offer"]


async def test_co_mail_04_a_dismissed_rejection_starts_the_count_again(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        assert to_confirm(client) == 0
        # "Not a rejection": the reader was wrong for this person, so trust starts again.
        confirmed_rejections(admin_db, connected, app["id"], 1, status="dismissed")
        assert to_confirm(client) == 10
        thread(gmail, name, rejection(name), "t-dismissed")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "saved"
        assert [s["proposed_stage"] for s in inbox(client)[0]["suggestions"]] == ["rejected"]


async def test_co_mail_old_mail_never_moves_a_stage_on_its_own_only_suggests(
    app_pool: AsyncConnectionPool,
    ingest_pool: AsyncConnectionPool,
    connected: Person,  # noqa: F811
    gmail: FakeGmail,  # noqa: F811
    admin_db: str,
    auto_off_after: None,
) -> None:
    name = company()
    with signed_in_client("ravi@example.com") as client:
        turn_on(client)
        app = apply_to(client, await posting(ingest_pool, "Platform Engineer", name))
        confirmed_rejections(admin_db, connected, app["id"], 10)
        old = replace(rejection(name), date=datetime.now(UTC) - timedelta(days=200))
        thread(gmail, name, old, "t-old")

        await run_sync(app_pool, gmail, connected)

        assert stage(client, app)["stage"] == "saved"  # the same mail 5 minutes old would move
        assert [s["proposed_stage"] for s in inbox(client)[-1]["suggestions"]] == ["rejected"]

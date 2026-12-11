"""NFR-10b: the public accessibility page lets anyone report a barrier, signed in or not (book
product/requirements.md NFR-10b, architecture/api.md §12, red team M18). Signed in, it is a support
ticket of kind accessibility_barrier; signed out, a separate report with no account, limited per
IP address. Fictional people only."""

import ast
from pathlib import Path
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

import careeros_api
from careeros_api.support_tickets import service
from tests.conftest import World
from tests.platform.test_limits import OTHER_PEER, client_from
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/public/support/barrier"


def _report(text: str, **extra: str) -> dict[str, str]:
    return {"text": text, "page": "/jobs", **extra}


def test_nfr_10b_anyone_can_report_a_barrier_without_an_account(
    world: World, admin_db: str
) -> None:
    marker = f"barrier {uuid7().hex}"
    with client_from(OTHER_PEER) as client:
        answer = client.post(URL, json=_report(marker, contact_email="reader@example.com"))
        assert answer.status_code == 202
        # The app can add a report, never read one back.
        assert client.get(URL).status_code == 405
        # Another site cannot post in the person's name.
        assert (
            client.post(
                URL, json=_report("x"), headers={"sec-fetch-site": "cross-site"}
            ).status_code
            == 403
        )
        assert client.post(URL, json={"text": ""}).status_code == 422
        assert client.post(URL, json=_report("x", contact_email="not an email")).status_code == 422
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT page, contact_email FROM barrier_reports WHERE text = %s", (marker,)
        ).fetchone()
    assert row == ("/jobs", "reader@example.com")


def test_nfr_10b_reports_are_limited_per_ip(world: World) -> None:
    peer = f"203.0.113.{uuid7().int % 250 + 1}"
    with client_from(peer, limit_barrier_reports_per_ip=2) as client:
        codes = [
            client.post(URL, json=_report("Button has no label")).status_code for _ in range(3)
        ]
    assert codes[:2] == [202, 202]
    assert codes[2] == 429


def test_nfr_10b_a_signed_in_barrier_is_a_ticket_of_its_kind(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(
            "/api/v1/support/tickets",
            json={
                "question": "The filter menu traps the keyboard.",
                "kind": "accessibility_barrier",
            },
        )
        assert made.status_code == 201
        assert made.json()["kind"] == "accessibility_barrier"
        plain = client.post("/api/v1/support/tickets", json={"question": "How do I export?"})
        assert plain.json()["kind"] == "help"
        listed = client.get("/api/v1/support/tickets").json()["items"]
    assert [t["kind"] for t in listed] == ["help", "accessibility_barrier"]


def _old_report(admin_db: str, marker: str, days_ago: int) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO barrier_reports (text, contact_email, created_at)"
            " VALUES (%s, 'reader@example.com', now() - make_interval(days => %s))",
            (marker, days_ago),
        )


@pytest.mark.anyio
async def test_nfr_10b_a_reporters_email_is_forgotten_after_90_days(
    queue_pool: AsyncConnectionPool, admin_db: str
) -> None:
    """Someone with no account left an email only to get an answer; after 90 days it goes and the
    report itself stays (architecture/security.md 5.1)."""
    old, recent = f"old {uuid7().hex}", f"recent {uuid7().hex}"
    _old_report(admin_db, old, 91)
    _old_report(admin_db, recent, 10)
    assert await service.forget_old_contacts(queue_pool) >= 1
    with psycopg.connect(admin_db) as conn:
        rows: dict[str, str | None] = dict(
            conn.execute(
                "SELECT text, contact_email FROM barrier_reports WHERE text IN (%s, %s)",
                (old, recent),
            ).fetchall()
        )
    assert rows == {old: None, recent: "reader@example.com"}


def test_nfr_10b_the_scheduler_forgets_old_contacts() -> None:
    src = Path(careeros_api.__file__).parent / "worker_main.py"
    scheduler = next(
        n
        for n in ast.walk(ast.parse(src.read_text()))
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_scheduler"
    )
    calls = {ast.unparse(n.func) for n in ast.walk(scheduler) if isinstance(n, ast.Call)}
    assert "support_service.forget_old_contacts" in calls

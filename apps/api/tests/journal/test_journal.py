"""The private journal: short dated entries only their writer can read, sealed at rest."""

from uuid import uuid7

import psycopg
import pytest

from tests.conftest import World
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

JOURNAL = "/api/v1/journal"


def fresh_email() -> str:
    return f"priya-{uuid7().hex[-10:]}@example.com"


def test_r414_write_read_edit_and_delete_an_entry(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.post(JOURNAL, json={"text": "  Two vendor calls today. Tired but OK.  "})
        second = client.post(JOURNAL, json={"text": "Learned to ask for the end client first."})
        listed = client.get(JOURNAL).json()
        changed = client.patch(f"{JOURNAL}/{first.json()['id']}", json={"text": "Tired. Rested."})
        deleted = client.delete(f"{JOURNAL}/{second.json()['id']}")
        after = client.get(JOURNAL).json()
    assert first.status_code == 201, first.text
    assert first.json()["text"] == "Two vendor calls today. Tired but OK."
    assert [e["text"] for e in listed["items"]] == [
        "Learned to ask for the end client first.",
        "Two vendor calls today. Tired but OK.",
    ]
    assert listed["next_cursor"] is None
    assert changed.status_code == 200, changed.text
    assert changed.json()["text"] == "Tired. Rested."
    assert changed.json()["created_at"] == first.json()["created_at"]
    assert changed.json()["updated_at"] >= first.json()["updated_at"]
    assert deleted.status_code == 204
    assert [e["text"] for e in after["items"]] == ["Tired. Rested."]


def test_r414_entries_come_in_pages_newest_first(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        for n in range(3):
            client.post(JOURNAL, json={"text": f"Day {n}"})
        page = client.get(JOURNAL, params={"limit": 2}).json()
        rest = client.get(JOURNAL, params={"limit": 2, "cursor": page["next_cursor"]}).json()
    assert [e["text"] for e in page["items"]] == ["Day 2", "Day 1"]
    assert [e["text"] for e in rest["items"]] == ["Day 0"]
    assert rest["next_cursor"] is None


def test_r414_empty_or_too_long_text_is_refused(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        empty = client.post(JOURNAL, json={"text": "   "})
        long = client.post(JOURNAL, json={"text": "x" * 4001})
        extra = client.post(JOURNAL, json={"text": "ok", "mood": 3})
    assert empty.status_code == 422
    assert long.status_code == 422
    assert extra.status_code == 422


def test_r414_entries_are_sealed_at_rest(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(JOURNAL, json={"text": "Zorvath Quillby never called back."}).json()
    with psycopg.connect(admin_db) as conn:
        row = conn.execute("SELECT t::text FROM journal_entries t WHERE id = %s", (made["id"],))
        found = row.fetchone()
    assert found is not None
    assert "quillby" not in found[0].lower()


def test_h7_nobody_else_can_read_change_or_delete_an_entry(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(JOURNAL, json={"text": "Ravi's own words, for Ravi only."}).json()
    with signed_in_client("meera@example.com") as meera:
        listed = meera.get(JOURNAL).json()
        changed = meera.patch(f"{JOURNAL}/{made['id']}", json={"text": "Meera was here"})
        deleted = meera.delete(f"{JOURNAL}/{made['id']}")
    with signed_in_client("ravi@example.com") as ravi:
        still = [e["text"] for e in ravi.get(JOURNAL, params={"limit": 100}).json()["items"]]
    assert made["id"] not in [e["id"] for e in listed["items"]]
    assert changed.status_code == 404
    assert deleted.status_code == 404
    assert "Ravi's own words, for Ravi only." in still


def test_h7_the_journal_needs_sign_in(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        listed = client.get(JOURNAL)
        written = client.post(JOURNAL, json={"text": "hello"})
    assert listed.status_code == 401
    assert written.status_code in (401, 403)

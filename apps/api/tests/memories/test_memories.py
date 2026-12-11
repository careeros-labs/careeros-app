"""What CareerOS remembers (CO-AI-05): rules the agent learned, each with where it came from; the
person reads, edits and deletes them, and can stop the learning. Fictional people only."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.memories import remember
from tests.account.test_export_coverage import KEK
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

URL = "/api/v1/memories"


def fresh_email() -> str:
    return f"lena-{uuid7().hex[-10:]}@example.com"


def principal(me: dict[str, str]) -> Principal:
    return Principal(UUID(me["id"]), UUID(me["workspace_id"]), b"")


async def test_co_ai_05_list_edit_and_delete_what_was_learned(
    app_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        empty = client.get(URL).json()
        who = principal(client.get("/api/v1/me").json())
        first = await remember(
            app_pool, who, "Never write 'passionate'.", "Your edit to a note, 3 Dec"
        )
        await remember(app_pool, who, "Sign off with 'Best'.", "Your edit to a reply, 4 Dec")
        listed = client.get(URL).json()
        changed = client.patch(f"{URL}/{first}", json={"text": "  Never write 'passion'.  "})
        deleted = client.delete(f"{URL}/{first}")
        after = client.get(URL).json()
    assert empty == {"items": [], "learn_from_edits": True}
    assert [(m["text"], m["source"]) for m in listed["items"]] == [
        ("Sign off with 'Best'.", "Your edit to a reply, 4 Dec"),
        ("Never write 'passionate'.", "Your edit to a note, 3 Dec"),
    ]
    assert changed.status_code == 200, changed.text
    assert changed.json()["text"] == "Never write 'passion'."
    assert changed.json()["source"] == "Your edit to a note, 3 Dec"
    assert deleted.status_code == 204
    assert [m["text"] for m in after["items"]] == ["Sign off with 'Best'."]


async def test_co_ai_05_learning_off_remembers_nothing_new(app_pool: AsyncConnectionPool) -> None:
    with signed_in_client(fresh_email()) as client:
        who = principal(client.get("/api/v1/me").json())
        off = client.put(f"{URL}/settings", json={"learn_from_edits": False})
        kept = await remember(app_pool, who, "Use short lines.", "Your edit, 5 Dec")
        listed = client.get(URL).json()
        on = client.put(f"{URL}/settings", json={"learn_from_edits": True})
    assert off.status_code == 200, off.text
    assert off.json() == {"learn_from_edits": False}
    assert kept is None
    assert listed == {"items": [], "learn_from_edits": False}
    assert on.json() == {"learn_from_edits": True}


async def test_co_ai_05_nobody_else_can_change_or_delete_your_memory(
    app_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as owner:
        who = principal(owner.get("/api/v1/me").json())
        made = await remember(app_pool, who, "Say 'contract' not 'gig'.", "Your edit, 6 Dec")
    with signed_in_client(fresh_email()) as other:
        seen = other.get(URL).json()
        changed = other.patch(f"{URL}/{made}", json={"text": "Hijacked."})
        deleted = other.delete(f"{URL}/{made}")
    assert seen["items"] == []
    assert changed.status_code == 404
    assert deleted.status_code == 404


def test_co_ai_05_an_empty_or_too_long_text_is_refused() -> None:
    with signed_in_client(fresh_email()) as client:
        gone = client.patch(f"{URL}/{uuid7()}", json={"text": "Fine."})
        blank = client.patch(f"{URL}/{uuid7()}", json={"text": "   "})
        long = client.patch(f"{URL}/{uuid7()}", json={"text": "x" * 501})
    assert gone.status_code == 404
    assert blank.status_code == 422
    assert long.status_code == 422


async def test_co_ai_05_export_holds_your_memories(app_pool: AsyncConnectionPool) -> None:
    with signed_in_client(fresh_email()) as client:
        who = principal(client.get("/api/v1/me").json())
        await remember(app_pool, who, "Lead with the visa line.", "Your edit, 7 Dec")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert data["memories"]["learn_from_edits"] is True
    assert [m["text"] for m in data["memories"]["items"]] == ["Lead with the visa line."]


async def test_co_ai_05_a_long_rule_is_cut_to_fit_not_refused(
    app_pool: AsyncConnectionPool,
) -> None:
    with signed_in_client(fresh_email()) as client:
        who = principal(client.get("/api/v1/me").json())
        made = await remember(app_pool, who, " " + "a" * 600, "s" * 300)
        listed = client.get(URL).json()
    assert made is not None
    assert len(listed["items"][0]["text"]) == 500
    assert len(listed["items"][0]["source"]) == 200

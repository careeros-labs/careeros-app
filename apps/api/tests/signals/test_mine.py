"""Hiring signals a person notes themselves (R-070): their own list, never a job, never another
person's. Fictional people and companies only."""

import json
from datetime import UTC, datetime
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/signals"


def note(company: str, **more: object) -> dict[str, object]:
    return {"company": company, "summary": "Raised a Series B to grow the data team"} | more


def test_r_070_a_noted_signal_is_listed_as_yours_newest_first(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.post(URL, json=note("Example Bank", happened_on="2026-12-01"))
        second = client.post(URL, json=note("Lina Health", source_url="https://news.example.com/1"))
        listed = client.get(URL).json()
        mine = client.get(URL, params={"kind": "mine"}).json()
        awards = client.get(URL, params={"kind": "award"}).json()
    assert (first.status_code, second.status_code) == (201, 201), first.text
    made = second.json()
    assert made["kind"] == "mine"
    assert made["company"] == "Lina Health"
    assert made["source_url"] == "https://news.example.com/1"
    assert made["amount_usd"] is None
    assert first.json()["happened_on"] == "2026-12-01"
    assert [s["company"] for s in listed["items"]] == ["Lina Health", "Example Bank"]
    assert mine["items"] == listed["items"]
    assert {s["kind"] for s in awards["items"]} <= {"award"}  # never mixed with yours
    assert made["id"] not in [s["id"] for s in awards["items"]]


def test_r_070_signals_come_page_by_page(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        for n in range(3):
            assert client.post(URL, json=note(f"Company {n}")).status_code == 201
        page = client.get(URL, params={"limit": 2}).json()
        rest = client.get(URL, params={"limit": 2, "cursor": page["next_cursor"]}).json()
        broken = client.get(URL, params={"cursor": "not-a-cursor"})
    assert [s["company"] for s in page["items"]] == ["Company 2", "Company 1"]
    assert [s["company"] for s in rest["items"]] == ["Company 0"]
    assert rest["next_cursor"] is None
    assert broken.status_code == 422


def test_r_070_a_signal_you_remove_is_gone(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=note("Example Bank")).json()
        gone = client.delete(f"{URL}/{made['id']}")
        again = client.delete(f"{URL}/{made['id']}")
        unknown = client.delete(f"{URL}/{uuid7()}")
        listed = client.get(URL).json()["items"]
    assert (gone.status_code, again.status_code, unknown.status_code) == (204, 404, 404)
    assert listed == []


def test_h7_another_person_never_sees_or_removes_your_signal(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json=note(f"Ravi Only {uuid7().hex[-6:]}")).json()
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(URL).json()["items"]
        removed = meera.delete(f"{URL}/{made['id']}")
    with signed_in_client("ravi@example.com") as ravi:
        still = [s["id"] for s in ravi.get(URL).json()["items"]]
    assert made["id"] not in [s["id"] for s in hers]
    assert removed.status_code == 404
    assert made["id"] in still


@pytest.mark.anyio
async def test_co_port_03_export_holds_your_signals(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    company = f"Zq Signal {uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        assert client.post(URL, json=note(company)).status_code == 201
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert company in [s["company"] for s in data["hiring_signals"]]

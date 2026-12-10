"""Live events (GET /api/v1/live): a person's open pages hear about their own finished work, by
ids only, and a page that reconnects gets what it missed. Nobody else's, not even a teammate's."""

import json
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from time import monotonic
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api import live
from careeros_api.live import repo, service
from careeros_api.platform.db import scoped_tx
from tests.account.test_account import fresh_email, work_all
from tests.conftest import Person, World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import GOOD, KEY, FakeModel, fake, tailor

pytestmark = pytest.mark.anyio

LIVE = "/api/v1/live"
Block = dict[str, str]


@pytest.fixture(autouse=True)
def quick_pings(monkeypatch: pytest.MonkeyPatch) -> None:
    # A ping every 0.1 s keeps every read short, so a missing event fails the test, never hangs it.
    monkeypatch.setattr(service, "PING_EVERY", 0.1)


def blocks(lines: Iterator[str], seconds: float = 10) -> Iterator[Block]:
    """The stream's messages as {field: value}; pings are skipped, but count against the time."""
    end = monotonic() + seconds
    block: Block = {}
    for line in lines:
        assert monotonic() < end, f"nothing came in {seconds} s"
        if line == "" and block:
            yield block
            block = {}
        elif line and not line.startswith(":"):
            name, _, value = line.partition(": ")
            block[name] = value


def next_event(stream: Iterator[Block]) -> tuple[int, dict[str, Any]]:
    block = next(b for b in stream if "data" in b)
    return int(block["id"]), json.loads(block["data"])


@contextmanager
def opened(client: TestClient, **request: Any) -> Iterator[Iterator[Block]]:
    with client.stream("GET", LIVE, **request) as answer:
        assert answer.status_code == 200, answer.read()
        yield blocks(answer.iter_lines())


async def announce(
    app_pool: AsyncConnectionPool, relay_pool: AsyncConnectionPool, who: Person
) -> str:
    """One finished task for `who`, written as the worker would, then numbered by the relay."""
    task_id = str(uuid7())
    async with scoped_tx(app_pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        data = {"task_id": task_id, "state": "succeeded"}
        await live.publish(conn, who.workspace_id, who.user_id, "task.done", data)
    async with relay_pool.connection() as conn:
        await repo.number_new(conn)
    return task_id


def test_co_api_03_the_stream_needs_a_signed_in_person(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        answer = client.get(LIVE)
    assert answer.status_code == 401
    assert answer.json()["error"]["code"] == "unauthenticated"


def test_co_api_03_the_stream_opens_unbuffered_with_retry_and_position_then_pings(
    world: World,
) -> None:
    with signed_in_client("ravi@example.com") as client, client.stream("GET", LIVE) as answer:
        headers = answer.headers
        lines = answer.iter_lines()
        opening = [next(lines) for _ in range(3)]
        assert ": ping" in [next(lines) for _ in range(4)]
    assert headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache"
    assert headers["x-accel-buffering"] == "no"
    assert "connect-src 'self'" in headers["content-security-policy"]
    # No `event:` line ever: the type is inside data, so one onmessage handler hears every type.
    assert opening[0].startswith("id: ")
    assert opening[1:] == ["retry: 5000", ""]


async def test_co_api_03_finished_work_reaches_only_its_owners_stream(
    app_pool: AsyncConnectionPool, relay_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    with (
        signed_in_client("ravi@example.com") as ravi,
        signed_in_client("meera@example.com") as meera,
        opened(ravi) as ravis,
        opened(meera) as meeras,
    ):
        next(ravis), next(meeras)
        ravi_task = await announce(app_pool, relay_pool, world.ravi)
        _, heard = next_event(ravis)
        # Ravi's earlier work (another test's) may still wait in the outbox and arrive first.
        skipped = []
        while heard["data"].get("task_id") != ravi_task:
            skipped.append(heard["data"].get("task_id"))
            _, heard = next_event(ravis)
        meera_task = await announce(app_pool, relay_pool, world.meera)
        _, meera_heard = next_event(meeras)
    assert heard["type"] == "task.done"
    assert heard["data"] == {"task_id": ravi_task, "state": "succeeded"}
    # Every event skipped on the way was Ravi's own work, so the skip cannot hide a leak.
    with psycopg.connect(admin_db) as conn:
        owners = conn.execute(
            "SELECT user_id FROM live_events WHERE data->>'task_id' = ANY(%s)", (skipped,)
        ).fetchall()
    assert [row[0] for row in owners] == [world.ravi.user_id] * len(skipped)
    # Meera's first event is her own: Ravi's, sent before it, never reached her.
    assert meera_heard["data"]["task_id"] == meera_task


@pytest.fixture
def team(admin_db: str) -> tuple[tuple[str, Person], tuple[str, Person]]:
    """Asha and Sam, members of one workspace: (email, person) each."""
    people = []
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Team') RETURNING id"
        ).fetchone()
        assert row is not None
        workspace_id: UUID = row[0]
        for role in ("owner", "member"):
            email = fresh_email()
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id", (email, role)
            ).fetchone()
            assert user is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, %s)",
                (workspace_id, user[0], role),
            )
            people.append((email, Person(user_id=user[0], workspace_id=workspace_id)))
    return people[0], people[1]


async def test_co_api_03_a_teammate_never_hears_your_events(
    app_pool: AsyncConnectionPool,
    relay_pool: AsyncConnectionPool,
    team: tuple[tuple[str, Person], tuple[str, Person]],
) -> None:
    (asha_email, asha), (_, sam) = team
    await announce(app_pool, relay_pool, sam)
    # From the very start: Sam's stored event would be the first one sent if it leaked.
    with signed_in_client(asha_email) as client, opened(client, params={"last_event_id": 0}) as s:
        next(s)
        ashas = await announce(app_pool, relay_pool, asha)
        _, heard = next_event(s)
    assert heard["data"]["task_id"] == ashas


async def test_co_api_03_a_reconnecting_page_gets_what_it_missed_in_order(
    app_pool: AsyncConnectionPool, relay_pool: AsyncConnectionPool, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        with opened(client) as stream:
            last_seen = next(stream)["id"]
        first = await announce(app_pool, relay_pool, world.ravi)
        second = await announce(app_pool, relay_pool, world.ravi)
        with opened(client, headers={"Last-Event-ID": last_seen}) as stream:
            next(stream)
            first_id, one = next_event(stream)
            second_id, two = next_event(stream)
        # A new tab cannot set the header, so it may send the last id it knows as a parameter.
        with opened(client, params={"last_event_id": last_seen}) as stream:
            next(stream)
            _, by_param = next_event(stream)
        with opened(
            client, headers={"Last-Event-ID": str(first_id)}, params={"last_event_id": last_seen}
        ) as stream:
            next(stream)
            _, header_wins = next_event(stream)
    assert first_id < second_id
    assert [one["data"]["task_id"], two["data"]["task_id"]] == [first, second]
    assert by_param["data"]["task_id"] == first
    assert header_wins["data"]["task_id"] == second


async def test_co_api_03_a_page_too_far_behind_is_told_to_reload(
    relay_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    with signed_in_client("ravi@example.com") as client:
        with opened(client) as stream:
            last_seen = next(stream)["id"]
        # 501 missed events: more than a replay sends.
        with psycopg.connect(admin_db) as conn:
            conn.execute(
                "INSERT INTO live_events (workspace_id, user_id, type, data)"
                " SELECT %s, %s, 'task.done', '{}' FROM generate_series(1, 501)",
                (world.ravi.workspace_id, world.ravi.user_id),
            )
        async with relay_pool.connection() as conn:
            await repo.number_new(conn)
        with opened(client, headers={"Last-Event-ID": last_seen}) as stream:
            behind = next(stream)
        # An id that was never this person's, or was forgotten after 7 days.
        with opened(client, headers={"Last-Event-ID": "1"}) as stream:
            unknown = next(stream)
    for opening in (behind, unknown):
        assert json.loads(opening["data"])["type"] == "stream.reset"
        assert opening["retry"] == "5000"
        assert int(opening["id"]) > int(last_seen)


def test_co_api_03_at_most_five_streams_per_person(world: World) -> None:
    with signed_in_client("ravi@example.com") as client, ExitStack() as four:
        for _ in range(4):
            four.enter_context(client.stream("GET", LIVE))
        with client.stream("GET", LIVE) as fifth:
            assert fifth.status_code == 200
            sixth = client.get(LIVE)
        # Closing a stream frees its place.
        with client.stream("GET", LIVE) as again:
            again_status = again.status_code
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "rate_limited"
    assert again_status == 200


def test_co_api_03_signing_out_ends_the_open_stream(
    world: World,
) -> None:
    with signed_in_client("ravi@example.com") as client, opened(client) as stream:
        next(stream)
        assert client.post("/auth/logout").status_code == 204
        # The stream ends by itself (blocks() fails the test if it is still open after 10 s).
        assert [b for b in stream if "data" in b] == []


def last_event_of(admin_db: str, user_id: UUID) -> tuple[str, dict[str, Any]]:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT type, data FROM live_events WHERE user_id = %s ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    assert row is not None
    return row[0], row[1]


@pytest.mark.parametrize(
    ("model", "state"),
    [(fake(GOOD), "succeeded"), (FakeModel(draft="not json"), "failed")],
    ids=["succeeded", "failed"],
)
async def test_co_api_03_an_ended_tailoring_announces_task_done_with_ids_only(
    ingest_pool: AsyncConnectionPool,
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    admin_db: str,
    world: World,
    model: FakeModel,
    state: str,
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        task, _ = await tailor(client, (ingest_pool, app_pool, queue_pool), model)
    assert last_event_of(admin_db, world.ravi.user_id) == (
        "task.done",
        {"task_id": task["id"], "state": state},
    )


async def test_co_api_03_a_ready_export_announces_task_done(
    app_pool: AsyncConnectionPool, queue_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    email = fresh_email()
    with signed_in_client(email) as client:
        export = client.post("/api/v1/me/export").json()
        await work_all(app_pool, queue_pool)
        user_id = UUID(client.get("/api/v1/me").json()["id"])
    assert last_event_of(admin_db, user_id) == (
        "task.done",
        {"task_id": export["id"], "state": "succeeded"},
    )


async def test_co_api_03_the_relay_numbers_new_events_and_forgets_them_after_7_days(
    app_pool: AsyncConnectionPool, relay_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    first = await announce(app_pool, relay_pool, world.ravi)
    async with scoped_tx(
        app_pool, user_id=world.ravi.user_id, workspace_id=world.ravi.workspace_id
    ) as conn:
        await live.publish(conn, world.ravi.workspace_id, world.ravi.user_id, "task.done", {})
    with psycopg.connect(admin_db) as conn:
        waiting = conn.execute("SELECT count(*) FROM live_events WHERE seq IS NULL").fetchone()
        conn.execute(
            "UPDATE live_events SET created_at = now() - interval '8 days'"
            " WHERE data ->> 'task_id' = %s",
            (first,),
        )
    async with relay_pool.connection() as conn:
        numbered = await repo.number_new(conn)
        forgotten = await repo.forget_old(conn)
    with psycopg.connect(admin_db) as conn:
        left = conn.execute(
            "SELECT count(*) FROM live_events WHERE data ->> 'task_id' = %s", (first,)
        ).fetchone()
        unnumbered = conn.execute("SELECT count(*) FROM live_events WHERE seq IS NULL").fetchone()
    assert waiting is not None
    assert waiting[0] >= 1
    assert numbered == waiting[0]
    assert forgotten >= 1
    assert left == (0,)
    assert unnumbered == (0,)


@pytest.mark.parametrize(
    "data",
    [
        {"note": "Ravi Kumar, Data Engineer at Example Bank"},
        {"state": "Succeeded"},
        {"state": "a" * 33},
        {"pay": 82.5},
        {"ids": [str(uuid7())]},
        {"job": {"id": str(uuid7())}},
        {"Company Name": "x"},
    ],
    ids=["text", "capitals", "long-word", "float", "list", "nested", "key"],
)
async def test_co_api_03_publish_refuses_anything_but_ids_counts_and_short_words(
    app_pool: AsyncConnectionPool, world: World, data: dict[str, Any]
) -> None:
    ravi = world.ravi
    async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as conn:
        with pytest.raises(ValueError, match="live event data"):
            await live.publish(conn, ravi.workspace_id, ravi.user_id, "task.done", data)
        fine = {"task_id": str(uuid7()), "state": "succeeded", "count": 3, "first": True}
        await live.publish(conn, ravi.workspace_id, ravi.user_id, "task.done", fine)

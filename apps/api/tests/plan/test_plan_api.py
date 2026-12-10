"""The plan over HTTP: save, read, findable, validation and other people's plans."""

from datetime import UTC, datetime
from uuid import uuid7

import psycopg
from fastapi.testclient import TestClient

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.insights.test_insights import add, owner
from tests.support.client import signed_in_client

PLAN = "/api/v1/plan"
CHICAGO = "America/Chicago"


def new_email() -> str:
    return f"plan-{uuid7().hex[-10:]}@example.com"


def test_co_trk_04_save_and_read_the_plan_with_real_counts(admin_db: str) -> None:
    email = new_email()
    with signed_in_client(email) as client:
        empty = client.get(PLAN, params={"tz": CHICAGO})
        assert empty.status_code == 200, empty.text
        assert empty.json()["week"]["applications_target"] is None
        assert empty.json()["time_zone"] == CHICAGO
        with psycopg.connect(admin_db, autocommit=True) as conn:
            now = datetime.now(UTC)
            add(conn, owner(conn, email), now, [("applied", now)])
            add(conn, owner(conn, email), now, [])  # saved only: not sent
        body = {
            "applications_target": 10,
            "messages_target": 5,
            "day_minutes": 30,
            "tasks": [{"text": "  Follow up with Example Bank ", "done": False}],
        }
        saved = client.put(PLAN, params={"tz": CHICAGO}, json=body)
        assert saved.status_code == 200, saved.text
        got = client.get(PLAN, params={"tz": CHICAGO}).json()
    assert got == saved.json()
    assert (got["week"]["applications_target"], got["week"]["messages_target"]) == (10, 5)
    assert got["week"]["applied"] == 1
    assert got["day"]["minutes"] == 30
    assert got["day"]["tasks"] == [{"text": "Follow up with Example Bank", "done": False}]
    assert got["findable"]["due"] is True


def test_plan_rejects_bad_input(world: World) -> None:
    with signed_in_client(new_email()) as client:
        task = {"text": "Apply", "done": False}
        for params, body in (
            ({"tz": "Mars/Base"}, {}),
            ({"tz": "../../etc/passwd"}, {}),
            ({}, {"tasks": [task] * 6}),
            ({}, {"tasks": [{"text": "   "}]}),
            ({}, {"day_minutes": 45}),
            ({}, {"applications_target": 101}),
            ({}, {"messages_target": -1}),
        ):
            response = client.put(PLAN, params=params, json=body)
            assert response.status_code == 422, (params, body)
            assert response.json()["error"]["code"] == "validation_failed"


def test_be_findable_done_and_snooze(world: World) -> None:
    with signed_in_client(new_email()) as client:
        done = client.post(f"{PLAN}/findable", json={"action": "done"})
        assert done.status_code == 200, done.text
        assert done.json()["findable"]["due"] is False
        assert done.json()["findable"]["last_done_at"] is not None
        snoozed = client.post(f"{PLAN}/findable", json={"action": "snooze"}).json()
        assert snoozed["findable"]["last_done_at"] == done.json()["findable"]["last_done_at"]
        assert snoozed["findable"]["snoozed_until"] is not None
        bad = client.post(f"{PLAN}/findable", json={"action": "later"})
    assert bad.status_code == 422


def test_co_trk_04_one_person_never_sees_another_persons_plan(admin_db: str) -> None:
    ravi, meera = new_email(), new_email()
    with signed_in_client(ravi) as client, psycopg.connect(admin_db, autocommit=True) as conn:
        assert client.put(PLAN, json={"applications_target": 12}).status_code == 200
        now = datetime.now(UTC)
        add(conn, owner(conn, ravi), now, [("applied", now)])
    with signed_in_client(meera) as client:
        body = client.get(PLAN).json()
    assert body["week"]["applications_target"] is None
    assert body["week"]["applied"] == 0


def test_co_trk_04_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        for response in (
            client.get(PLAN),
            client.put(PLAN, json={}),
            client.post(f"{PLAN}/findable", json={"action": "done"}),
        ):
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "unauthenticated"

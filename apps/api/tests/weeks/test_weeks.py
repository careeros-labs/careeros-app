"""The weekly rhythm (book CO-UX-13): which weeks the person opened the weekly review and pressed
Done. "3 of 4 weeks reviewed": a paused week never counts against, no streak, no alarm."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid7

from fastapi.testclient import TestClient

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

RHYTHM = "/api/v1/weeks/rhythm"


def monday(weeks_ago: int) -> date:
    today = datetime.now(UTC).date()
    return today - timedelta(days=today.weekday()) - timedelta(weeks=weeks_ago)


def reviewed(week: date) -> str:
    return f"/api/v1/weeks/{week.isoformat()}/reviewed"


def paused(week: date) -> str:
    return f"/api/v1/weeks/{week.isoformat()}/paused"


def test_co_ux_13_a_pause_week_and_the_open_week_never_count_against(admin_db: str) -> None:
    with signed_in_client(f"rhythm.{uuid7().hex[-8:]}@example.com") as client:
        empty = client.get(RHYTHM).json()
        assert empty["reviewed"] == 0
        assert empty["text"] == "No weekly review yet"  # weeks before the first one never count
        assert [w["state"] for w in empty["weeks"]] == ["before", "before", "before", "open"]
        assert client.post(reviewed(monday(1))).status_code == 200
        assert client.post(reviewed(monday(2))).status_code == 200
        assert client.post(reviewed(monday(2))).status_code == 200  # pressing twice: still one
        got = client.post(paused(monday(3))).json()
    assert [w["state"] for w in got["weeks"]] == ["paused", "reviewed", "reviewed", "open"]
    assert [w["week_start"] for w in got["weeks"]] == [monday(n).isoformat() for n in (3, 2, 1, 0)]
    assert got["reviewed"] == 2
    assert got["counted"] == 2
    assert got["text"] == "2 of 2 weeks reviewed"


def test_co_ux_13_a_missed_week_counts_and_this_week_counts_once_reviewed(admin_db: str) -> None:
    with signed_in_client(f"rhythm.{uuid7().hex[-8:]}@example.com") as client:
        client.post(reviewed(monday(3)))
        client.post(reviewed(monday(0)))
        got = client.get(RHYTHM).json()
    assert [w["state"] for w in got["weeks"]] == ["reviewed", "missed", "missed", "reviewed"]
    assert (got["reviewed"], got["counted"]) == (2, 4)
    assert got["text"] == "2 of 4 weeks reviewed"


def test_co_ux_13_reviewing_a_paused_week_ends_the_pause(admin_db: str) -> None:
    with signed_in_client(f"rhythm.{uuid7().hex[-8:]}@example.com") as client:
        client.post(paused(monday(1)))
        got = client.post(reviewed(monday(1))).json()
    assert got["weeks"][2]["state"] == "reviewed"


def test_co_ux_13_only_a_monday_in_the_past_or_this_week(admin_db: str) -> None:
    with signed_in_client(f"rhythm.{uuid7().hex[-8:]}@example.com") as client:
        tuesday = monday(1) + timedelta(days=1)
        assert client.post(reviewed(tuesday)).status_code == 422
        assert client.post(reviewed(monday(-1))).status_code == 422
        assert client.post("/api/v1/weeks/not-a-date/reviewed").status_code == 422


def test_co_ux_13_not_signed_in_is_401(world: World, admin_db: str) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        assert client.get(RHYTHM).status_code == 401
        assert client.post(reviewed(monday(1))).status_code == 401
        assert client.post(paused(monday(1))).status_code == 401


def test_co_ux_13_another_person_never_sees_or_changes_my_weeks(admin_db: str) -> None:
    with (
        signed_in_client(f"mine.{uuid7().hex[-8:]}@example.com") as mine,
        signed_in_client(f"other.{uuid7().hex[-8:]}@example.com") as other,
    ):
        mine.post(reviewed(monday(1)))
        theirs = other.get(RHYTHM).json()
        other.post(paused(monday(1)))
        after = mine.get(RHYTHM).json()
    assert theirs["reviewed"] == 0
    assert after["weeks"][2]["state"] == "reviewed"

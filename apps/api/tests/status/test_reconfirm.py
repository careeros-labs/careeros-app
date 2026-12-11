"""CO-USR-05: the person's status dates are their own words, never guessed by AI, and they are
asked again every 90 days and when a rule changes state."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.status import clocks
from careeros_api.status.rule_changes import last_change
from careeros_api.status.rule_changes import last_change_of as changed_on
from tests.conftest import World
from tests.profile.test_contact import new_profile
from tests.status.test_status_clocks import fresh_email, today
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"
PREFS = "/api/v1/profiles/{}/preferences"
SRC = Path(clocks.__file__).resolve().parents[1]


def test_co_usr_05_the_last_state_change_is_the_newest_date_of_a_rule_that_changed() -> None:
    rules = [
        {"id": "a", "state": "in_force"},  # never changed in our records
        {"id": "b", "state": "proposed", "date": "2026-09-11"},
        {"id": "c", "state": "expired", "date": "2026-03-01", "state_since": "2026-10-02"},
    ]
    assert changed_on(rules) == date(2026, 10, 2)
    assert changed_on(rules[:1]) is None


def test_co_usr_05_the_shipped_rules_have_a_last_change() -> None:
    assert last_change() == date(2026, 9, 11)  # the H-1B grace proposal


def test_co_usr_05_a_date_saved_before_a_rule_changed_state_is_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved = datetime(2026, 9, 1, tzinfo=UTC)
    now = datetime(2026, 9, 20, tzinfo=UTC)  # 19 days: far from the 90-day mark
    monkeypatch.setattr(clocks, "last_change", lambda: date(2026, 9, 11))
    assert clocks.needs_confirm(saved, now) is True
    monkeypatch.setattr(clocks, "last_change", lambda: date(2026, 8, 31))
    assert clocks.needs_confirm(saved, now) is False
    monkeypatch.setattr(clocks, "last_change", lambda: None)
    assert clocks.needs_confirm(saved, now) is False
    assert clocks.needs_confirm(saved, now + timedelta(days=80)) is True  # 90 days


def test_co_usr_05_saving_a_date_again_after_a_rule_change_confirms_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ends = (today() + timedelta(days=200)).isoformat()
    with signed_in_client(fresh_email()) as client:
        client.put(f"{URL}/ead_end", json={"ends_on": ends, "consent": True})
        monkeypatch.setattr(clocks, "last_change", lambda: today() + timedelta(days=1))
        asked = client.get(URL).json()["clocks"][0]["needs_confirm"]
        monkeypatch.setattr(clocks, "last_change", lambda: today())
        client.put(f"{URL}/ead_end", json={"ends_on": ends, "consent": True})
        after = client.get(URL).json()["clocks"][0]["needs_confirm"]
    assert (asked, after) == (True, False)


def test_co_usr_05_no_ai_code_reads_or_writes_the_status() -> None:
    """The status and its dates come only from the person's own save; the AI code lives in
    tailor/ and nothing in status/ or the work status save imports it."""
    for path in [*(SRC / "status").glob("*.py"), SRC / "profile" / "service.py"]:
        text = path.read_text()
        assert "anthropic" not in text, path.name
        assert "careeros_api.tailor" not in text, path.name


def _h1b_rules_changed(monkeypatch: pytest.MonkeyPatch, days_ago: int) -> None:
    """The rules that touch an H-1B last changed state `days_ago`; no other status has any."""
    changed = today() - timedelta(days=days_ago)
    monkeypatch.setattr(clocks, "last_change_for", lambda s: changed if s == "h1b" else None)


def _save_h1b(client: TestClient, admin_db: str, days_ago: int) -> str:
    profile_id = new_profile(client)
    saved = client.put(
        PREFS.format(profile_id), json={"work_status": "h1b", "work_status_consent": True}
    )
    assert saved.status_code == 200, saved.text
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE profile_facts SET created_at = created_at - make_interval(days => %s)"
            " WHERE profile_id = %s",
            (days_ago, profile_id),
        )
    return profile_id


def test_co_usr_05_a_rule_change_after_you_saved_your_status_asks_for_the_status_again(
    world: World, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _h1b_rules_changed(monkeypatch, 3)
    with signed_in_client(fresh_email()) as client:
        _save_h1b(client, admin_db, 5)
        asked = client.get(URL).json()
        confirmed = client.post("/api/v1/me/legal/confirm")
        after = client.get(URL).json()
    assert confirmed.status_code == 200, confirmed.text
    assert asked["work_status_needs_confirm"] is True
    assert asked["work_status_rule_changed_on"] == (today() - timedelta(days=3)).isoformat()
    assert (after["work_status_needs_confirm"], after["work_status_rule_changed_on"]) == (
        False,
        None,
    )


def test_co_usr_05_a_rule_that_changed_before_you_saved_does_not_ask(
    world: World, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _h1b_rules_changed(monkeypatch, 6)
    with signed_in_client(fresh_email()) as client:
        _save_h1b(client, admin_db, 2)
        got = client.get(URL).json()
    assert got["work_status_needs_confirm"] is False


def test_co_usr_05_a_rule_for_another_status_does_not_ask(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _h1b_rules_changed(monkeypatch, 3)
    with signed_in_client(fresh_email()) as client:
        pid = new_profile(client)
        client.put(PREFS.format(pid), json={"work_status": "opt", "work_status_consent": True})
        got = client.get(URL).json()
    assert got["work_status_needs_confirm"] is False


def test_co_usr_05_the_asking_never_blanks_the_status_for_fillers(
    world: World, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Question 87 is open: only the person's own 90-day "still true" (CO-ANS-09) holds fillers."""
    _h1b_rules_changed(monkeypatch, 3)
    with signed_in_client(fresh_email()) as client:
        pid = _save_h1b(client, admin_db, 5)
        assert client.get(URL).json()["work_status_needs_confirm"] is True
        kept = client.get(PREFS.format(pid)).json()
    assert kept["work_status"] == "h1b"

"""CO-USR-05: the person's status dates are their own words, never guessed by AI, and they are
asked again every 90 days and when a rule changes state."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from careeros_api.status import clocks
from careeros_api.status.rule_changes import last_change
from careeros_api.status.rule_changes import last_change_of as changed_on
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email, today
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"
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

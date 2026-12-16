"""CO-USR-06 and CO-USR-07: a date clock warns from its rule's warn_at, and the shorter of the
person's clocks is compared with the dated "typical search" value to offer deadline mode."""

from datetime import timedelta

from careeros_api.status.clocks import deadline_offer
from careeros_api.status.grace import warning_for
from careeros_api.status.rules_file import rules
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email, today
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"
REMINDER = "{} days or fewer left (a CareerOS reminder, not a legal deadline)."


def test_co_usr_06_a_warning_starts_at_the_first_warn_at_day_and_names_the_closest_one() -> None:
    marks = [90, 60, 30]
    assert warning_for(91, marks) is None
    assert warning_for(90, marks) == REMINDER.format(90)
    assert warning_for(45, marks) == REMINDER.format(60)
    assert warning_for(0, marks) == REMINDER.format(30)
    assert warning_for(-1, marks) is None  # the passed date has its own words
    assert warning_for(10, []) is None


def test_co_usr_06_the_rules_file_says_the_warn_at_days_are_our_own_reminders() -> None:
    assert "not a legal deadline" in rules()["warn_at_note"]


def test_co_usr_06_every_shipped_date_clock_has_warn_at_days_from_the_rules_file() -> None:
    for kind, rule in rules()["clocks"].items():
        assert rule["warn_at"] == sorted(rule["warn_at"], reverse=True), kind
        assert rule["warn_at"], kind


def test_co_usr_07_deadline_mode_is_offered_for_a_clock_shorter_than_a_typical_search() -> None:
    typical = rules()["typical_search"]
    assert typical["days"] == 102
    found = deadline_offer([("EAD ends", 60), ("OPT ends", 300)], typical)
    assert found is not None
    assert (found.label, found.days_left, found.typical_days) == ("EAD ends", 60, 102)
    assert deadline_offer([("OPT ends", 300)], typical) is None
    assert deadline_offer([("EAD ends", 102)], typical) is None  # equal is not shorter
    assert deadline_offer([], typical) is None


def test_co_usr_06_the_status_answer_carries_the_warning_and_the_offer(world: World) -> None:
    soon = today() + timedelta(days=25)
    with signed_in_client(fresh_email()) as client:
        calm = client.get(URL).json()
        client.put(f"{URL}/ead_end", json={"ends_on": soon.isoformat(), "consent": True})
        body = client.get(URL).json()
    assert calm["deadline_offer"] is None
    [clock] = body["clocks"]
    assert clock["warning"] == "30 days or fewer left (a CareerOS reminder, not a legal deadline)."
    assert body["deadline_offer"]["days_left"] == 25
    assert body["deadline_offer"]["typical_days"] == 102

"""CO-USR-06: on STEM OPT a new job's start date starts a 10-day reminder to tell the DSO."""

from datetime import date, timedelta

from careeros_api.status.clocks import reporting_reminders
from careeros_api.status.rules_file import rules
from tests.conftest import World
from tests.status.test_h1b_grace import _save
from tests.status.test_status_clocks import URL, contract, fresh_email, today
from tests.support.client import signed_in_client

DAY = date(2027, 3, 10)


def rule() -> dict[str, object]:
    found: dict[str, object] = rules()["reporting"]
    return found


def test_co_usr_06_the_reminder_counts_ten_days_from_the_start_and_only_near_today() -> None:
    starts = [DAY - timedelta(days=40), DAY - timedelta(days=3), DAY + timedelta(days=5)]
    found = reporting_reminders(starts, DAY, rule())
    assert [(r.start_date, r.due_on, r.days_left) for r in found] == [
        (DAY - timedelta(days=3), DAY + timedelta(days=7), 7),
        (DAY + timedelta(days=5), DAY + timedelta(days=15), 15),
    ]
    assert (
        found[0].act == "Submit a new Form I-983 to your DSO within 10 days of starting this job."
    )
    assert "within 10 days of starting the new practical training" in found[0].source
    assert (
        found[0].source_url
        == "https://studyinthestates.dhs.gov/students-stem-opt-reporting-requirements"
    )


def test_co_usr_06_a_past_due_reminder_stays_for_a_month_with_negative_days() -> None:
    [late] = reporting_reminders([DAY - timedelta(days=14)], DAY, rule())
    assert late.days_left == -4


def test_co_usr_06_the_reminder_shows_only_for_stem_opt(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        contract(client, "w2", today() - timedelta(days=2))
        _save(client, "h1b", None)
        other = client.get(URL).json()["reporting"]
        _save(client, "stem_opt", None)
        stem = client.get(URL).json()["reporting"]
    assert other == []
    assert [r["days_left"] for r in stem] == [8]

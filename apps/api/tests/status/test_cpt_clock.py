"""CO-USR-06: CPT months. Worked out on read from a start and end date the person typed (full-time
CPT only); 12 months or more of full-time CPT ends OPT eligibility (rule in status_clocks.json)."""

from datetime import date, timedelta

from careeros_api.status.clocks import in_force_value
from careeros_api.status.cpt import add_months, cpt_clock
from careeros_api.status.rules_file import rules
from tests.conftest import World
from tests.status.test_status_clocks import fresh_email, today
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"
RULE = rules()["cpt"]


def test_co_usr_06_months_used_count_whole_months_up_to_today_or_the_end_date() -> None:
    running = cpt_clock(date(2026, 6, 15), None, date(2026, 12, 14), 12, RULE)
    assert (running.months_used, running.days_left, running.over_limit) == (5, 183, False)
    done = cpt_clock(date(2026, 6, 15), date(2026, 9, 15), date(2026, 12, 14), 12, RULE)
    assert (done.months_used, done.days_left, done.warning) == (3, None, None)


def test_co_usr_06_twelve_months_of_full_time_cpt_gives_the_eligibility_note() -> None:
    just_short = cpt_clock(date(2025, 12, 15), None, date(2026, 12, 14), 12, RULE)
    assert just_short.eligibility_note is None
    assert (
        just_short.warning == "30 days or fewer left (a CareerOS reminder, not a legal deadline)."
    )
    over = cpt_clock(date(2025, 12, 15), date(2026, 12, 15), date(2026, 12, 20), 12, RULE)
    assert (over.over_limit, over.months_used) == (True, 12)
    assert over.eligibility_note is not None
    assert over.warning is None


def test_co_usr_06_a_leap_day_start_reaches_twelve_months_the_same_day_the_note_shows() -> None:
    assert add_months(date(2028, 2, 29), 12) == date(2029, 2, 28)
    c = cpt_clock(date(2028, 2, 29), None, date(2029, 2, 28), 12, RULE)
    assert (c.over_limit, c.months_used) == (True, 12)


def test_co_usr_06_a_proposed_rule_never_changes_the_cpt_limit() -> None:
    name = "cpt_full_time_limit_months"
    shipped = rules()["rules"]
    assert in_force_value(shipped, name) == 12
    proposal = {"id": "p", "state": "proposed", "sets": {name: 6}}
    assert in_force_value([*shipped, proposal], name) == 12


def test_co_usr_06_the_cpt_rule_names_its_official_page() -> None:
    rule = next(r for r in rules()["rules"] if r["id"] == "cpt_full_time_12")
    assert rule["state"] == "in_force"
    assert rule["source_url"] == "https://www.ice.gov/sevis/practical-training"
    assert rules()["cpt"]["warn_at"] == sorted(rules()["cpt"]["warn_at"], reverse=True)


def test_co_usr_06_the_status_answer_has_the_cpt_clock_and_no_cpt_row_in_clocks(
    world: World,
) -> None:
    start = today() - timedelta(days=365 - 20)
    with signed_in_client(fresh_email()) as client:
        assert client.get(URL).json()["cpt"] is None
        saved = client.put(f"{URL}/cpt", json={"cpt_start": start.isoformat(), "consent": True})
        body = client.get(URL).json()
    assert saved.status_code == 200
    assert body["clocks"] == []  # the CPT dates are not permit end-date rows
    assert body["cpt"]["months_used"] == 11
    assert body["cpt"]["days_left"] in (20, 21)  # a leap day in between
    assert "CareerOS reminder" in body["cpt"]["warning"]


def test_co_usr_06_cpt_dates_need_consent_and_an_end_not_before_the_start(world: World) -> None:
    day = today().isoformat()
    with signed_in_client(fresh_email()) as client:
        refused = client.put(f"{URL}/cpt", json={"cpt_start": day, "consent": False})
        backwards = client.put(
            f"{URL}/cpt",
            json={
                "cpt_start": day,
                "cpt_end": (today() - timedelta(days=1)).isoformat(),
                "consent": True,
            },
        )
        assert client.get(URL).json()["cpt"] is None
    assert refused.json()["error"]["code"] == "consent_required"
    assert backwards.status_code == 422


def test_co_usr_06_saving_again_replaces_and_delete_removes_both_dates(world: World) -> None:
    a, b = today() - timedelta(days=200), today() - timedelta(days=100)
    with signed_in_client(fresh_email()) as client:
        client.put(
            f"{URL}/cpt",
            json={"cpt_start": a.isoformat(), "cpt_end": b.isoformat(), "consent": True},
        )
        assert client.get(URL).json()["cpt"]["months_used"] == 3
        client.put(f"{URL}/cpt", json={"cpt_start": a.isoformat(), "consent": True})
        assert client.get(URL).json()["cpt"]["months_used"] == 6  # the end date is gone
        assert client.delete(f"{URL}/cpt").status_code == 204
        assert client.get(URL).json()["cpt"] is None


def test_co_usr_06_another_persons_cpt_dates_are_invisible(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        client.put(f"{URL}/cpt", json={"cpt_start": today().isoformat(), "consent": True})
        assert client.get(URL).json()["cpt"] is not None
    with signed_in_client(fresh_email()) as other:
        assert other.get(URL).json()["cpt"] is None

"""H-1B 60-day grace period (8 CFR 214.1(l)(2)): date math and the clock in /me/status."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg

from careeros_api.status.grace import grace
from careeros_api.status.schemas import H1bGraceOut
from tests.conftest import World
from tests.profile.test_contact import new_profile
from tests.support.client import signed_in_client

URL = "/api/v1/me/status"
PREFS = "/api/v1/profiles/{}/preferences"


def some(found: H1bGraceOut | None) -> H1bGraceOut:
    assert found is not None
    return found


def test_sixty_days_cap() -> None:
    g = some(grace(date(2026, 12, 1), None, date(2026, 12, 10), 60))
    assert (g.days_used, g.days_left, g.total_days, g.ends_on) == (9, 51, 60, date(2027, 1, 30))
    assert g.ended is False


def test_i94_earlier_wins() -> None:
    g = some(grace(date(2026, 12, 1), date(2026, 12, 20), date(2026, 12, 10), 60))
    assert (g.ends_on, g.total_days, g.days_left, g.days_used) == (date(2026, 12, 20), 19, 10, 9)


def test_i94_later_is_ignored() -> None:
    g = some(grace(date(2026, 12, 1), date(2027, 6, 1), date(2026, 12, 1), 60))
    assert g.ends_on == date(2027, 1, 30)


def test_leap_day_counts() -> None:
    assert some(grace(date(2028, 1, 1), None, date(2028, 1, 1), 60)).ends_on == date(2028, 3, 1)


def test_today_is_the_last_day() -> None:
    g = some(grace(date(2026, 12, 10), None, date(2026, 12, 10), 60))
    assert (g.days_used, g.days_left, g.ended) == (0, 60, False)


def test_past_the_end_is_zero_and_calm() -> None:
    g = some(grace(date(2026, 9, 1), None, date(2026, 12, 10), 60))
    assert (g.days_used, g.days_left, g.ended) == (60, 0, True)


def test_future_last_day_is_unknown_never_more_than_the_total() -> None:
    assert grace(date(2026, 12, 20), None, date(2026, 12, 10), 60) is None


def _save(client: Any, status: str | None, last: str | None, i94: str | None = None) -> None:
    have = client.get("/api/v1/profiles").json()
    pid = have[0]["id"] if have else new_profile(client)
    body = {
        "work_status": status,
        "work_status_consent": status is not None,
        "h1b_last_work_day": last,
        "h1b_i94_end": i94,
    }
    assert client.put(PREFS.format(pid), json=body).status_code == 200


def test_clock_shows_for_h1b_with_a_last_day_and_never_for_another_person(world: World) -> None:
    last = datetime.now(UTC).date() - timedelta(days=15)
    with signed_in_client(f"h1b-{uuid7().hex[-10:]}@example.com") as client:
        assert client.get(URL).json()["h1b_grace"] is None
        _save(client, "h1b", last.isoformat())
        g = client.get(URL).json()["h1b_grace"]
        assert (g["days_used"], g["days_left"], g["total_days"]) == (15, 45, 60)
        assert g["ends_on"] == (last + timedelta(days=60)).isoformat()
        assert "lawyer" in g["note"]
    with signed_in_client(f"h1b-{uuid7().hex[-10:]}@example.com") as other:
        assert other.get(URL).json()["h1b_grace"] is None


def test_no_clock_without_h1b_or_without_a_last_day(world: World) -> None:
    last = (datetime.now(UTC).date() - timedelta(days=5)).isoformat()
    with signed_in_client(f"h1b-{uuid7().hex[-10:]}@example.com") as client:
        _save(client, "opt", last)
        assert client.get(URL).json()["h1b_grace"] is None
        _save(client, "h1b", None)
        assert client.get(URL).json()["h1b_grace"] is None


def test_removing_or_changing_the_status_deletes_every_version_of_the_dates(
    world: World, admin_db: str
) -> None:
    keys = ["pref.h1b_last_work_day", "pref.h1b_i94_end"]
    sql = "SELECT key FROM profile_facts WHERE profile_id = %s AND key = ANY(%s)"
    last = (datetime.now(UTC).date() - timedelta(days=5)).isoformat()
    with signed_in_client(f"h1b-{uuid7().hex[-10:]}@example.com") as client:
        _save(client, "h1b", last, "2027-03-01")
        _save(client, "h1b", "2026-12-01", "2027-03-01")  # a second version of the last day
        pid = client.get("/api/v1/profiles").json()[0]["id"]
        body = {"work_status": "opt", "work_status_consent": True}
        assert client.put(PREFS.format(pid), json=body).status_code == 200
        with psycopg.connect(admin_db) as conn:
            assert conn.execute(sql, (pid, keys)).fetchall() == []
        _save(client, "h1b", last)
        assert client.put(PREFS.format(pid), json={}).status_code == 200
        with psycopg.connect(admin_db) as conn:
            assert conn.execute(sql, (pid, keys)).fetchall() == []


def test_a_last_work_day_after_today_is_refused(world: World) -> None:
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    with signed_in_client(f"h1b-{uuid7().hex[-10:]}@example.com") as client:
        pid = new_profile(client)
        body = {"work_status": "h1b", "work_status_consent": True, "h1b_last_work_day": tomorrow}
        refused = client.put(PREFS.format(pid), json=body)
        assert refused.status_code == 422
        assert "h1b_last_work_day" in refused.text
        body["h1b_last_work_day"] = datetime.now(UTC).date().isoformat()
        assert client.put(PREFS.format(pid), json=body).status_code == 200


TN_E3 = "tn_e3_grace_days"


def _save_detail(client: Any, detail: str | None, last: str | None, status: str = "other") -> Any:
    have = client.get("/api/v1/profiles").json()
    pid = have[0]["id"] if have else new_profile(client)
    body = {
        "work_status": status,
        "work_status_consent": True,
        "work_status_detail": detail,
        "h1b_last_work_day": last,
    }
    return client.put(PREFS.format(pid), json=body)


def test_co_usr_06_tn_and_e3_get_a_60_day_grace_clock_with_warn_at_warnings(world: World) -> None:
    for detail, days_ago, left, warned in (("tn", 15, 45, False), ("e3", 40, 20, True)):
        last = (datetime.now(UTC).date() - timedelta(days=days_ago)).isoformat()
        with signed_in_client(f"tn-{uuid7().hex[-10:]}@example.com") as client:
            assert _save_detail(client, detail, last).status_code == 200
            body = client.get(URL).json()
        g = body["visa_grace"]
        assert (g["kind"], g["days_left"], g["total_days"]) == (detail, left, 60)
        assert body["h1b_grace"] is None
        assert (g["warning"] is not None) is warned
        if warned:
            assert "not a legal deadline" in g["warning"]
        assert "uscis.gov" in g["source_url"]


def test_co_usr_06_tn_e3_grace_needs_the_detail_and_is_private(world: World) -> None:
    last = (datetime.now(UTC).date() - timedelta(days=5)).isoformat()
    with signed_in_client(f"tn-{uuid7().hex[-10:]}@example.com") as client:
        assert _save_detail(client, None, last).status_code == 200
        assert client.get(URL).json()["visa_grace"] is None
        _save_detail(client, "tn", last)
        assert client.get("/api/v1/profiles").json()
        _save_detail(client, "tn", last, status="opt")  # another status: the detail is dropped
        pid = client.get("/api/v1/profiles").json()[0]["id"]
        assert client.get(PREFS.format(pid)).json()["work_status_detail"] is None
        assert client.get(URL).json()["visa_grace"] is None
    with signed_in_client(f"tn-{uuid7().hex[-10:]}@example.com") as other:
        assert other.get(URL).json()["visa_grace"] is None


def test_co_usr_06_a_proposal_to_end_the_grace_never_changes_the_tn_e3_clock() -> None:
    from careeros_api.status.clocks import in_force_value
    from careeros_api.status.rules_file import rules

    shipped = rules()["rules"]
    proposal = {"id": "p", "state": "proposed", "sets": {TN_E3: 0}}
    assert in_force_value([*shipped, proposal], TN_E3) == 60
